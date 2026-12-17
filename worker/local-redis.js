import { spawn } from 'node:child_process'
import { existsSync, mkdirSync, readdirSync } from 'node:fs'
import { join } from 'node:path'
import { fileURLToPath } from 'node:url'

const dataDir = fileURLToPath(new URL('../.redis.local/', import.meta.url))
mkdirSync(dataDir, { recursive: true })

const bundled = readdirSync(dataDir, { withFileTypes: true })
  .filter((entry) => entry.isDirectory() && entry.name.startsWith('Redis-'))
  .map((entry) => join(dataDir, entry.name, 'redis-server.exe'))
  .find(existsSync)
const executable = process.env.REDIS_SERVER || bundled || 'redis-server'
const port = process.env.REDIS_PORT || '6379'
const redis = spawn(executable, [
  '--bind', '127.0.0.1', '--protected-mode', 'yes', '--port', port,
  '--appendonly', 'yes', '--maxmemory-policy', 'noeviction',
], { cwd: dataDir, stdio: 'inherit', windowsHide: true })

redis.on('error', () => {
  console.error('Redis could not start. Install Redis or set REDIS_SERVER to the Redis executable.')
  process.exitCode = 1
})
redis.on('exit', (code) => { process.exitCode = code ?? 0 })
process.once('SIGINT', () => redis.kill())
process.once('SIGTERM', () => redis.kill())
