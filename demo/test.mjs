import assert from 'node:assert/strict'
import { execFileSync } from 'node:child_process'
import { mkdtempSync, readFileSync, rmSync, symlinkSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { fileURLToPath } from 'node:url'
import { inflateSync } from 'node:zlib'
import { generate, draw, photos, members } from './weekend.mjs'

const root = mkdtempSync(join(tmpdir(), 'postcards-'))
try {
  const dest = join(root, 'demo')
  generate(dest)
  assert.throws(() => generate(dest), { code: 'EEXIST' })
  assert.deepEqual(JSON.parse(readFileSync(join(dest, 'weekend.json'))), { members, photos })
  const frames = []
  for (const p of photos) {
    const data = readFileSync(join(dest, p.file))
    assert.deepEqual(data, draw(p))
    assert.ok(p.members.every(id => members.some(m => m.id === id)))
    assert.ok(Date.parse(p.takenAt))
    assert.equal(data.readUInt32BE(0), 0x89504e47)
    const rgb = inflateSync(data.subarray(41, 41 + data.readUInt32BE(33)))
    assert.equal(rgb.length, (960 * 3 + 1) * 640)
    if (p.series) frames.push(rgb)
  }
  assert.equal(frames.length, 3)
  for (const f of frames.slice(1)) {
    const changed = f.reduce((n, byte, i) => n + (byte !== frames[0][i]), 0)
    assert.ok(changed > 0 && changed < 0.05 * f.length)
  }
  assert.equal(new Set(photos.map(p => p.camera)).size, 2)
  assert.ok(photos.some(p => p.late && p.event === 'trip'))
  assert.ok(photos.some(p => p.event === 'home-05' && p.pet))
  // CLI invocation must still run when reached through a symlinked path (e.g. /tmp on macOS).
  const scriptPath = fileURLToPath(new URL('./weekend.mjs', import.meta.url))
  const linkPath = join(root, 'weekend-link.mjs')
  const cliDest = join(root, 'from-symlink')
  let linked = false
  try {
    symlinkSync(scriptPath, linkPath)
    linked = true
  } catch (err) {
    if (process.platform !== 'win32' || (err.code !== 'EPERM' && err.code !== 'EACCES')) throw err
  }
  if (linked) {
    execFileSync(process.execPath, [linkPath, cliDest], { stdio: 'pipe' })
    assert.deepEqual(JSON.parse(readFileSync(join(cliDest, 'weekend.json'))), { members, photos })
    assert.deepEqual(readFileSync(join(cliDest, photos[0].file)), draw(photos[0]))
  }
  // Importing from stdin ("node --input-type=module -") sets argv[1] to "-", which must not throw.
  const stdinOut = execFileSync(process.execPath, ['--input-type=module', '-'], {
    input: `import { photos } from ${JSON.stringify(new URL('./weekend.mjs', import.meta.url).href)}; console.log(photos.length)\n`,
    encoding: 'utf8',
    stdio: ['pipe', 'pipe', 'pipe']
  })
  assert.equal(stdinOut.trim(), String(photos.length))
  console.log('Weekend passed with two cameras, simultaneous events, late arrival and three similar frames.')
} finally {
  rmSync(root, { recursive: true })
}
