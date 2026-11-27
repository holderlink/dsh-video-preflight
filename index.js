/**
 * dsh-video-preflight — local upload checks for Bilibili creators.
 *
 * One tool: video_preflight. It wraps the bundled Python/ffprobe/ffmpeg/Pillow
 * checker. No network, no Bilibili API, no upload.
 */
import { execFile } from 'node:child_process'
import { promisify } from 'node:util'
import { existsSync } from 'node:fs'
import path from 'node:path'
import { fileURLToPath } from 'node:url'

const execFileAsync = promisify(execFile)
const HERE = path.dirname(fileURLToPath(import.meta.url))
const SCRIPT = path.join(HERE, 'vendor', 'preflight.py')

export const name = 'video-preflight'
export const inject = ['tools']

function pythonCandidates() {
  const bundled = process.env.USERPROFILE
    ? path.join(process.env.USERPROFILE, '.dsh', 'dsh-runtimes', 'dsh-primary-runtime', 'dependencies', 'python', 'python.exe')
    : undefined
  return [process.env.PREFLIGHT_PYTHON, bundled, 'python', 'python3']
    .filter(Boolean)
    .filter((c, i, all) => all.indexOf(c) === i)
    .filter((c) => !path.isAbsolute(c) || existsSync(c))
}

let cachedPython
async function runWith(command, args, signal) {
  try {
    const { stdout, stderr } = await execFileAsync(command, [SCRIPT, ...args], {
      timeout: 60000,
      windowsHide: true,
      maxBuffer: 4 * 1024 * 1024,
      encoding: 'utf8',
      signal,
    })
    return (stdout || stderr || '').trim()
  } catch (error) {
    const detail = [error?.stdout, error?.stderr].filter(Boolean).join('\n').trim()
    const wrapped = new Error(detail || error?.message || 'video_preflight failed')
    wrapped.code = error?.code
    throw wrapped
  }
}

async function runPreflight(args, signal) {
  const candidates = cachedPython ? [cachedPython] : pythonCandidates()
  let last
  for (const c of candidates) {
    try {
      const text = await runWith(c, args, signal)
      cachedPython = c
      return text
    } catch (error) {
      last = error
      if (error?.code === 'ENOENT' || error?.code === 'EACCES' || c === 'python' || c === 'python3') continue
      throw error
    }
  }
  throw last ?? new Error('no Python interpreter found; set PREFLIGHT_PYTHON')
}

const tool = {
  name: 'video_preflight',
  description:
    'Check a local video and optional cover before uploading to Bilibili. Uses ffprobe/ffmpeg for duration, resolution, fps, audio, loudness and Pillow for the cover. Also checks title/description/tag limits and returns PASS/WARN/FAIL with fix hints. Local only: no network, no upload.',
  parameters: {
    type: 'object',
    additionalProperties: false,
    required: ['file'],
    properties: {
      file: { type: 'string', description: 'Absolute path to the video file.' },
      cover: { type: 'string', description: 'Optional absolute path to the cover image.' },
      title: { type: 'string', description: 'Planned Bilibili title; checked against the 80-character limit.' },
      desc: { type: 'string', description: 'Planned description; checked against the 2000-character limit.' },
      tags: {
        type: 'array',
        items: { type: 'string' },
        description: 'Planned tags; checked for the 1-10 limit.',
      },
      aiDeclare: {
        type: 'boolean',
        description: 'Whether the upload will declare AI-generated content. Default true; false adds a warning.',
      },
      json: { type: 'boolean', description: 'Return the full report as JSON instead of text.' },
    },
  },
  output: {
    schema: { type: 'string' },
    render(_args, value) {
      return [{ type: 'text', text: String(value) }]
    },
  },
  async execute(args, exec) {
    const cli = ['--file', path.resolve(args.file)]
    if (args.cover) cli.push('--cover', path.resolve(args.cover))
    if (args.title) cli.push('--title', args.title)
    if (args.desc) cli.push('--desc', args.desc)
    if (Array.isArray(args.tags)) cli.push('--tags-json', JSON.stringify(args.tags))
    cli.push('--ai-declare', args.aiDeclare === false ? 'false' : 'true')
    if (args.json === true) cli.push('--json')
    return runPreflight(cli, exec.signal)
  },
}

export function apply(ctx) {
  ctx.effect(() => ctx.tools.register(tool))
}
