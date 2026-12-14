// Run with Node: generates a small folder of made-up scanned paper photos.
import { deflateSync } from 'node:zlib'
import { mkdirSync, writeFileSync } from 'node:fs'
import { dirname, join } from 'node:path'
import { pathToFileURL } from 'node:url'

export const scanYear = '2026'
export const folders = ['box-1994', 'loose-prints']
export const members = [
  { id: 'ivy', name: 'Ivy', kind: 'person', aliases: ['Iv'] },
  { id: 'kit', name: 'Kit', kind: 'person', aliases: [] },
  { id: 'pip', name: 'Pip', kind: 'pet', aliases: [] }
]

// Six fictional scans across two subfolders:
// - three carry a scanner's EXIF date from scanYear (2026)
// - two carry no EXIF date at all
// - one carries a real old EXIF date (1994)
export const photos = [
  { id: 'scan-01', folder: 'box-1994', file: 'box-1994/scan-01.png', dateKind: 'scanner', exifDate: '2026:07:10 14:20:05', members: ['ivy', 'kit'], pet: false },
  { id: 'scan-02', folder: 'box-1994', file: 'box-1994/scan-02.png', dateKind: 'none', exifDate: null, members: ['ivy'], pet: false },
  { id: 'scan-03', folder: 'box-1994', file: 'box-1994/scan-03.png', dateKind: 'old', exifDate: '1994:08:20 11:30:00', members: ['kit'], pet: false },
  { id: 'scan-04', folder: 'loose-prints', file: 'loose-prints/scan-04.png', dateKind: 'scanner', exifDate: '2026:07:10 14:25:12', members: ['ivy', 'pip'], pet: false },
  { id: 'scan-05', folder: 'loose-prints', file: 'loose-prints/scan-05.png', dateKind: 'scanner', exifDate: '2026:07:11 09:05:40', members: ['kit', 'ivy'], pet: false },
  { id: 'scan-06', folder: 'loose-prints', file: 'loose-prints/scan-06.png', dateKind: 'none', exifDate: null, members: ['pip'], pet: true }
]

function uint32(n) {
  const b = Buffer.alloc(4)
  b.writeUInt32BE(n >>> 0)
  return b
}

function chunk(type, bytes) {
  const contents = Buffer.concat([Buffer.from(type, 'ascii'), bytes])
  let crc = -1
  for (const byte of contents) {
    crc ^= byte
    for (let j = 0; j < 8; j++) crc = (crc >>> 1) ^ (crc & 1 ? 0xedb88320 : 0)
  }
  return Buffer.concat([uint32(bytes.length), contents, uint32(~crc)])
}

// Minimal big-endian TIFF/Exif block with IFD0 -> ExifIFD(34665) -> DateTimeOriginal(36867).
export function exifPayload(dateString) {
  if (!/^\d{4}:\d{2}:\d{2} \d{2}:\d{2}:\d{2}$/.test(dateString)) {
    throw new Error(`Invalid EXIF date: ${dateString}`)
  }
  const buf = Buffer.alloc(64)
  buf.write('MM', 0, 'ascii')
  buf.writeUInt16BE(42, 2)
  buf.writeUInt32BE(8, 4) // IFD0 offset
  // IFD0 at 8: 1 entry (ExifIFDPointer = 0x8769)
  buf.writeUInt16BE(1, 8)
  buf.writeUInt16BE(0x8769, 10)
  buf.writeUInt16BE(4, 12) // LONG
  buf.writeUInt32BE(1, 14)
  buf.writeUInt32BE(26, 18) // ExifIFD offset
  buf.writeUInt32BE(0, 22) // next IFD
  // ExifIFD at 26: 1 entry (DateTimeOriginal = 0x9003)
  buf.writeUInt16BE(1, 26)
  buf.writeUInt16BE(0x9003, 28)
  buf.writeUInt16BE(2, 30) // ASCII
  buf.writeUInt32BE(20, 32)
  buf.writeUInt32BE(44, 36) // value offset
  buf.writeUInt32BE(0, 40) // next IFD
  buf.write(dateString + '\0', 44, 'ascii')
  return buf
}

// Six visually distinct scenes so similarity checks never confuse two different scans.
const SCENES = [
  { sky: 0xf4c997, ground: 0x385e72, accent: 0xd94f30, sunX: 140, sunY: 120, bandY: 310, stripes: 0 },
  { sky: 0x8ecae6, ground: 0x4f772d, accent: 0xffb703, sunX: 520, sunY: 110, bandY: 240, stripes: 1 },
  { sky: 0x264653, ground: 0xe76f51, accent: 0xf4a261, sunX: 330, sunY: 220, bandY: 270, stripes: 2 },
  { sky: 0xdbe7e4, ground: 0x1d3557, accent: 0xa8dadc, sunX: 480, sunY: 95, bandY: 190, stripes: 3 },
  { sky: 0x6d597a, ground: 0xb56576, accent: 0xeaac8b, sunX: 200, sunY: 170, bandY: 340, stripes: 4 },
  { sky: 0xfefae0, ground: 0x606c38, accent: 0xbc6c25, sunX: 390, sunY: 130, bandY: 280, stripes: 5 }
]

export function draw(photo) {
  const index = Number(photo.id.split('-')[1]) - 1
  const scene = SCENES[index]
  if (!scene) throw new Error(`Unknown scan id: ${photo.id}`)
  const w = 640, h = 480, stride = w * 3 + 1
  const pixels = Buffer.alloc(h * stride)

  function rect(x, y, width, height, color) {
    const ink = Buffer.from([(color >> 16) & 255, (color >> 8) & 255, color & 255])
    const left = Math.max(0, Math.round(x)), right = Math.min(w, Math.round(x + width))
    if (left >= right) return
    for (let j = Math.max(0, Math.round(y)); j < Math.min(h, Math.round(y + height)); j++) {
      const row = j * stride + 1
      pixels.fill(ink, row + left * 3, row + right * 3)
    }
  }

  function disc(cx, cy, r, color) {
    for (let dy = -r; dy <= r; dy++) {
      const dx = Math.sqrt(r * r - dy * dy)
      rect(cx - dx, cy + dy, 2 * dx, 1, color)
    }
  }

  // Slight warm paper border like a scanned print, then distinct bold shapes per photo.
  rect(0, 0, w, h, 0xf7f1e3)
  rect(18, 18, w - 36, h - 36, scene.sky)
  rect(18, scene.bandY, w - 36, h - 18 - scene.bandY, scene.ground)
  disc(scene.sunX, scene.sunY, 46 + (index % 3) * 14, scene.accent)

  // Distinct geometric landmark per scan so both dHash and 16x16 RGB differ widely.
  if (scene.stripes === 0) {
    rect(430, 140, 72, 230, 0xfaf3e0)
    rect(430, 180, 72, 34, scene.accent)
    rect(430, 255, 72, 34, scene.accent)
  } else if (scene.stripes === 1) {
    rect(90, 175, 220, 165, 0xfdf0d5)
    rect(130, 230, 62, 110, 0x3a2e39)
    rect(225, 220, 54, 54, 0x219ebc)
  } else if (scene.stripes === 2) {
    for (let k = 0; k < 120; k++) rect(140 + k, 270 - k, 260 - 2 * k, 2, 0x2a9d8f)
    rect(210, 320, 220, 48, 0xf4f1de)
  } else if (scene.stripes === 3) {
    for (let t = 0; t < 4; t++) {
      const tx = 80 + t * 135
      rect(tx + 34, 240, 22, 140, 0x4a3428)
      disc(tx + 45, 200 - (t % 2) * 28, 56, 0x2d6a4f)
    }
  } else if (scene.stripes === 4) {
    rect(70, 80, 180, 260, 0x2b2d42)
    rect(340, 160, 210, 210, 0xedf2f4)
    disc(445, 265, 58, 0xef233c)
  } else {
    for (let b = 0; b < 5; b++) rect(50 + b * 110, 110 + b * 36, 86, 260 - b * 30, b % 2 ? 0x283618 : 0xdda15e)
  }

  const chunks = [
    Buffer.from('89504e470d0a1a0a', 'hex'),
    chunk('IHDR', Buffer.concat([uint32(w), uint32(h), Buffer.from([8, 2, 0, 0, 0])]))
  ]
  if (photo.exifDate) chunks.push(chunk('eXIf', exifPayload(photo.exifDate)))
  chunks.push(chunk('IDAT', deflateSync(pixels)), chunk('IEND', Buffer.alloc(0)))
  return Buffer.concat(chunks)
}

export function generate(dir) {
  mkdirSync(dir, { mode: 0o700 })
  for (const sub of folders) mkdirSync(join(dir, sub), { mode: 0o700 })
  for (const p of photos) {
    const out = join(dir, p.file)
    mkdirSync(dirname(out), { recursive: true, mode: 0o700 })
    writeFileSync(out, draw(p), { flag: 'wx' })
  }
  writeFileSync(
    join(dir, 'scans.json'),
    JSON.stringify({ scanYear, folders, members, photos }, null, 2) + '\n',
    { flag: 'wx' }
  )
}

if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) {
  if (process.argv.length !== 3) throw Error('Supply a new output directory')
  generate(process.argv[2])
}
