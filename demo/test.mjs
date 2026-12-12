import assert from 'node:assert/strict'
import { mkdtempSync, readFileSync, rmSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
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
  console.log('Weekend passed with two cameras, simultaneous events, late arrival and three similar frames.')
} finally {
  rmSync(root, { recursive: true })
}
