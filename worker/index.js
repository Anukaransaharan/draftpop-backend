import { randomUUID } from 'node:crypto'
import { existsSync } from 'node:fs'
import { fileURLToPath } from 'node:url'
import { DelayedError, Queue, UnrecoverableError, Worker } from 'bullmq'
import IORedis from 'ioredis'
import { publishers } from './publishers.js'

const envFile = fileURLToPath(new URL('../.env', import.meta.url))
if (existsSync(envFile)) process.loadEnvFile(envFile)

const redisUrl = process.env.REDIS_URL || 'redis://127.0.0.1:6379'
const backendUrl = process.env.PUBLISH_BACKEND_URL || 'http://127.0.0.1:8000'
const workerToken = process.env.PUBLISH_WORKER_TOKEN
const queueName = process.env.PUBLISH_QUEUE_NAME || 'draftpop-publishing'

if (!workerToken) throw new Error('Set PUBLISH_WORKER_TOKEN in .env for Django and the worker.')

const queueConnection = new IORedis(redisUrl, { maxRetriesPerRequest: 1 })
const workerConnection = new IORedis(redisUrl, { maxRetriesPerRequest: null })
const queue = new Queue(queueName, { connection: queueConnection })

async function backend(path = '', body) {
  const response = await fetch(new URL(`/api/internal/publishing/${path}`, backendUrl), {
    method: body ? 'POST' : 'GET',
    headers: { Authorization: `Bearer ${workerToken}`, 'Content-Type': 'application/json' },
    body: body ? JSON.stringify(body) : undefined,
    signal: AbortSignal.timeout(20000),
  })
  if (!response.ok) throw new Error(`Publishing API returned HTTP ${response.status}.`)
  return response.json()
}

const worker = new Worker(queueName, async (job, lockToken) => {
  const id = job.data.publicationId
  const executionId = randomUUID()
  const input = await backend(`${id}/begin/`, { execution_id: executionId })

  if (input.action === 'skip') return
  if (input.action === 'delay') {
    await job.moveToDelayed(Date.parse(input.until), lockToken)
    throw new DelayedError()
  }

  let result
  try {
    const published = await publishers[input.platform].publish(input)
    result = { success: true, provider_id: published.id, detail: 'Mock publishing completed.' }
  } catch (error) {
    result = { success: false, detail: error.message.slice(0, 300) }
  }

  const { retry } = await backend(`${id}/complete/`, { execution_id: executionId, ...result })
  if (retry) throw new Error(result.detail)
  if (!result.success) throw new UnrecoverableError(result.detail)
}, { connection: workerConnection, concurrency: 3 })

let shuttingDown = false
let lastError = ''

function report(error) {
  if (error.message === lastError) return
  lastError = error.message
  console.error(`Mock publishing worker: ${error.message}`)
}

queueConnection.on('error', report)
workerConnection.on('error', report)
worker.on('error', report)
worker.on('ready', () => console.log('Mock publishing worker ready.'))

async function dispatch() {
  if (shuttingDown) return
  try {
    const jobs = await backend()
    if (jobs.length && !shuttingDown) {
      await queue.addBulk(jobs.map((job) => ({
        name: 'mock-publish',
        data: { publicationId: job.id },
        opts: {
          jobId: job.id,
          delay: Math.max(0, Date.parse(job.available_at) - Date.now()),
          attempts: 3,
          backoff: { type: 'exponential', delay: 2000 },
          removeOnComplete: true,
          removeOnFail: true,
        },
      })))
    }
    lastError = ''
  } catch (error) {
    if (!shuttingDown) report(error)
  }
  if (!shuttingDown) dispatchTimer = setTimeout(dispatch, 1500)
}

let dispatchTimer
dispatch()

async function stop() {
  if (shuttingDown) return
  shuttingDown = true
  clearTimeout(dispatchTimer)
  await Promise.allSettled([worker.close(), queue.close()])
  workerConnection.disconnect()
  queueConnection.disconnect()
}

process.once('SIGINT', stop)
process.once('SIGTERM', stop)
