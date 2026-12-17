import { createHash } from 'node:crypto'

function mockPublisher(platform) {
  return {
    async publish({ publication, simulation, attempt, post, media }) {
      if (simulation === 'always' || (simulation === 'once' && attempt === 1)) {
        throw new Error('Simulated publishing failure.')
      }

      const caption = [post.caption, post.cta, post.hashtags.join(' ')].filter(Boolean).join('\n\n')
      const image = media ? Buffer.from(media.content, 'base64') : null
      if (!caption.trim()) {
        throw new Error('The mock post needs a caption.')
      }

      const digest = createHash('sha256').update(caption)
      if (image) digest.update(image)
      const fingerprint = digest.digest('hex').slice(0, 12)
      return { id: `mock-${platform}-${publication}-${fingerprint}` }
    },
  }
}

export const publishers = {
  facebook: mockPublisher('facebook'),
  instagram: mockPublisher('instagram'),
}
