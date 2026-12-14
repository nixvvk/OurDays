import assert from 'node:assert/strict'
import { mkdtempSync, readFileSync, rmSync, statSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { inflateSync } from 'node:zlib'
import { draw, exifPayload, folders, generate, members, photos, scanYear } from './scans.mjs'

function pngChunks(buf) {
  assert.equal(buf.readUInt32BE(0), 0x89504e47)
  const out = []
  let pos = 8
  while (pos < buf.length) {
    const len = buf.readUInt32BE(pos)
    const type = buf.subarray(pos + 4, pos + 8).toString('ascii')
    const data = buf.subarray(pos + 8, pos + 8 + len)
    out.push({ type, data })
    pos += 12 + len
  }
  return out
}

const root = mkdtempSync(join(tmpdir(), 'ourdays-scans-'))
try {
  const dest = join(root, 'scans')
  generate(dest)
  assert.throws(() => generate(dest), { code: 'EEXIST' })

  assert.equal(folders.length, 2)
  for (const sub of folders) assert.ok(statSync(join(dest, sub)).isDirectory())

  const manifest = JSON.parse(readFileSync(join(dest, 'scans.json'), 'utf8'))
  assert.deepEqual(manifest, { scanYear, folders, members, photos })

  const kinds = new Set()
  const seenPixels = []
  for (const p of photos) {
    kinds.add(p.dateKind)
    assert.ok(folders.includes(p.folder))
    assert.ok(p.members.every(id => members.some(m => m.id === id)))
    const data = readFileSync(join(dest, p.file))
    assert.deepEqual(data, draw(p))
    const chunks = pngChunks(data)
    const idat = chunks.find(c => c.type === 'IDAT')
    const rgb = inflateSync(idat.data)
    assert.equal(rgb.length, (640 * 3 + 1) * 480)
    seenPixels.push(rgb)

    const exif = chunks.find(c => c.type === 'eXIf')
    if (p.exifDate) {
      assert.ok(exif, `${p.id} must carry an eXIf chunk`)
      assert.deepEqual(exif.data, exifPayload(p.exifDate))
      assert.equal(exif.data.subarray(44, 63).toString('ascii'), p.exifDate)
    } else {
      assert.equal(exif, undefined, `${p.id} must have no eXIf chunk`)
    }
  }

  assert.deepEqual(kinds, new Set(['scanner', 'none', 'old']))
  assert.ok(photos.filter(p => p.dateKind === 'scanner').every(p => p.exifDate.startsWith(scanYear + ':')))
  assert.equal(photos.filter(p => p.dateKind === 'old').length, 1)
  assert.ok(!photos.find(p => p.dateKind === 'old').exifDate.startsWith(scanYear + ':'))
  assert.ok(photos.some(p => p.dateKind === 'none' && p.exifDate === null))

  // Every pair of generated scans is visually distinct.
  for (let i = 0; i < seenPixels.length; i++) {
    for (let j = i + 1; j < seenPixels.length; j++) {
      let diff = 0
      for (let k = 0; k < seenPixels[i].length; k += 19) {
        if (seenPixels[i][k] !== seenPixels[j][k]) diff++
      }
      assert.ok(diff > seenPixels[i].length / 190, `scans ${i + 1} and ${j + 1} look too similar`)
    }
  }

  console.log('Made-up scans passed: two subfolders, scanner dates, missing dates and one old date.')
} finally {
  rmSync(root, { recursive: true })
}
