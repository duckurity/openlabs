import { execFile } from 'node:child_process'
import { readFileSync } from 'node:fs'
import { relative, sep } from 'node:path'
import { promisify } from 'node:util'
import lastModified from 'fumadocs-mdx/plugins/last-modified'
import rehypePrettyCode from 'rehype-pretty-code'
import { z } from 'zod'
import {
  defineConfig,
  defineDocs,
  frontmatterSchema,
} from 'fumadocs-mdx/config'

import { transformers } from './lib/mdx'
import { TRACKS } from './lib/tracks'
import { cn } from '@/lib/utils'

export const docs = defineDocs({
  dir: 'content',
  docs: {
    schema: frontmatterSchema.extend({
      track: z.enum(TRACKS).optional(),
      difficulty: z
        .enum(['easy', 'medium', 'hard', 'insane'])
        .optional(),
      port: z.string().optional(),
      verified: z.boolean().optional(),
      score: z.number().min(0).max(100).optional(),
      score_grade: z.string().optional(),
      author_name: z.string().optional(),
      author_url: z.string().optional(),
      author_avatar: z.string().optional(),
      author_date: z.string().optional(),
      verifier_name: z.string().optional(),
      verifier_url: z.string().optional(),
      verifier_avatar: z.string().optional(),
      ogImage: z.string().optional(),
      type: z.string().optional(),
      key: z.string().optional(),
      slug: z.string().optional(),
      intent: z.string().optional(),
      keywords: z
        .object({
          primary: z.string().optional(),
          secondary: z.array(z.string()).optional(),
        })
        .optional(),
      linksTo: z.array(z.string()).optional(),
    }),
    postprocess: {
      includeProcessedMarkdown: true,
    },
  },
})

function documentDates() {
  const catalog = process.env.OPENLABS_SITE_CATALOG
  if (!catalog) return lastModified()

  const runGit = promisify(execFile)
  let dates: Record<string, string> | undefined
  return lastModified({
    async versionControl(file) {
      if (!dates) {
        const state = JSON.parse(readFileSync('.openlabs/site-catalog.json', 'utf8'))
        if (state.digest !== process.env.OPENLABS_SITE_CATALOG_SHA256) {
          throw new Error('Site catalog changed. Run pnpm sync:labs with the new pin.')
        }
        dates = state.dates as Record<string, string>
      }
      const path = relative(process.cwd(), file).split(sep).join('/')
      const published = dates[path]
      if (published) return new Date(published)

      try {
        const { stdout } = await runGit('git', ['log', '-1', '--format=%aI', '--', path])
        return stdout.trim() ? new Date(stdout.trim()) : null
      } catch {
        return null
      }
    },
  })
}

export default defineConfig({
  mdxOptions: {
    rehypePlugins: (plugins) => {
      plugins.shift()
      plugins.push([
        rehypePrettyCode,
        {
          theme: {
            dark: 'github-dark',
            light: 'github-light-default',
          },
          transformers,
          onVisitTitle(node: { properties: Record<string, unknown> }) {
            node.properties['class'] = cn(
              'not-prose',
              node.properties['class']?.toString()
            )
          },
        },
      ])
      return plugins
    },
  },
  plugins: [documentDates()],
})
