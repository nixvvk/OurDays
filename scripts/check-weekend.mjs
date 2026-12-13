// A deliberately small contract double for the Swift client's network path.
// It accepts only the generated pictures, binds loopback and has no storage.
import assert from 'node:assert/strict'
import { spawn } from 'node:child_process'
import { mkdtempSync, rmSync } from 'node:fs'
import { createServer } from 'node:http'
import { once } from 'node:events'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { draw, members, photos, generate } from '../demo/weekend.mjs'

const root = mkdtempSync(join(tmpdir(), 'album-check-'))
const dir = join(root, 'weekend')
const batches = new Map(), libraries = new Map(), published = new Set()
const events = new Map()
const edits = { title: 'The walk', note: 'Bright and windy', cover: 'frame-2', split: ['frame-6'] }
let error
function check(req, bytes) {
  const json = () => JSON.parse(bytes.toString())
  const endpoint = req.method + ' ' + req.url
  if (endpoint === 'GET /api/import/info') return [200, { contract: 2, album: 'Paper Coast', members }]
  if (endpoint === 'GET /api/uploads/status') return [200, {
    enabled: true, indexReady: true, keepsOriginals: true, tripRule: true,
    error: '', maxBatch: 3, maxFileBytes: 41943040, formats: ['PNG']
  }]
  if (endpoint === 'POST /api/import/known') {
    const body = json()
    assert.equal(body.source, 'apple-photos')
    assert.ok(body.photos.length && body.photos.length <= 2000)
    for (const { id, rev } of body.photos) {
      const photo = photos.find(p => p.id + '/L0/001' === id)
      assert.ok(photo && photo.takenAt === rev)
      const prior = libraries.get(photo.camera)
      assert.ok(!prior || prior === body.library)
      libraries.set(photo.camera, body.library)
    }
    return [200, { known: [] }]
  }
  if (endpoint === 'POST /api/import/batches') {
    const id = (batches.size + 1).toString(16).padStart(32, '0')
    assert.equal(json().source, 'apple-photos')
    batches.set(id, { library: json().library, files: new Map() })
    return [201, { id }]
  }
  const id = req.url.split('/')[4]
  const batch = batches.get(id)
  assert.ok(batch)
  if (endpoint === 'POST /api/uploads/batches/' + id + '/files') {
    const h = req.headers
    const photo = photos.find(p => p.id === h['x-upload-id'])
    assert.ok(photo)
    assert.equal(libraries.get(photo.camera), batch.library)
    assert.equal(h['content-type'], 'application/octet-stream')
    assert.equal(decodeURIComponent(h['x-file-name']), photo.file)
    const instant = new Date(photo.takenAt)
    const offset = -instant.getTimezoneOffset()
    const wall = new Date(instant.getTime() + offset * 60000).toISOString().slice(0, 19)
    const two = n => String(n).padStart(2, '0')
    const zone = offset === 0 ? 'Z' : (offset > 0 ? '+' : '-') +
      two(Math.floor(Math.abs(offset) / 60)) + ':' + two(Math.abs(offset) % 60)
    assert.equal(h['x-taken-at'], wall + zone)
    assert.equal(h['x-source-id'], photo.id + '/L0/001')
    assert.equal(h['x-source-rev'], photo.takenAt)
    assert.equal(h['x-location'], [photo.latitude, photo.longitude].join(','))
    assert.deepEqual(bytes, draw(photo))
    assert.ok(!published.has(photo.id))
    batch.files.set(photo.id, photo)
    assert.ok(batch.files.size <= 3)
    return [202, {}]
  }
  if (endpoint === 'GET /api/uploads/batches/' + id) {
    return [200, { files: [...batch.files.values()].map(p => ({ id: p.id, name: p.file, status: 'ready' })) }]
  }
  assert.equal(endpoint, 'POST /api/import/batches/' + id + '/finish')
  const rows = json().photos
  assert.equal(rows.length, batch.files.size)
  assert.deepEqual(new Set(rows.map(p => p.id)), new Set(batch.files.keys()))
  for (const row of rows) {
    const p = batch.files.get(row.id)
    assert.deepEqual(row.members, [...p.members].sort())
    assert.equal(row.pet, p.pet)
    if (p.late) {
      assert.equal(published.size, photos.length - 1)
      Object.assign(events.get('trip'), edits)
    }
    // Fake placement only. Production placement needs a separate service test.
    const key = p.latitude > 39 ? 'trip' : 'home-' + p.takenAt.slice(8, 10)
    assert.equal(p.event, key)
    if (!events.has(key)) events.set(key, { frames: [] })
    events.get(key).frames.push(p.id)
    published.add(p.id)
  }
  return [200, { added: rows.length, alreadyInAlbum: 0, waiting: 0, failed: 0, events: [] }]
}

const server = createServer(async (req, res) => {
  try {
    const chunks = []
    let size = 0
    for await (const chunk of req) {
      size += chunk.length
      if (size > 1000000) throw Error('Unexpected request size')
      chunks.push(chunk)
    }
    const [code, body] = check(req, Buffer.concat(chunks))
    res.writeHead(code, { 'Content-Type': 'application/json' }).end(JSON.stringify(body))
  } catch (problem) {
    error = problem
    res.writeHead(400).end(JSON.stringify({ error: 'Unexpected fixture request' }))
  }
})
try {
  generate(dir)
  server.listen(0, '127.0.0.1')
  await once(server, 'listening')
  const client = spawn(process.argv[2], [String(server.address().port), dir],
    { stdio: 'inherit', timeout: 180000 })
  const [code] = await once(client, 'exit')
  if (error) throw error
  assert.equal(code, 0)
  assert.equal(published.size, photos.length)
  assert.equal(new Set(libraries.values()).size, 2)
  assert.equal(events.size, 5)
  const { frames, ...manual } = events.get('trip')
  assert.deepEqual(manual, edits)
  assert.equal(frames.length, 5)
  console.log('Loopback check passed for nine illustrated photos, one trip and four home days.')
} finally {
  server.close()
  rmSync(root, { recursive: true })
}
