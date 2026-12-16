// Run with Node. The inputs below are the entire library.
import { deflateSync } from 'node:zlib'
import { existsSync, mkdirSync, realpathSync, writeFileSync } from 'node:fs'
import { join } from 'node:path'
import { pathToFileURL } from 'node:url'

export const members = [
  { id: 'ivy', name: 'Ivy', kind: 'person', aliases: ['Iv'] },
  { id: 'kit', name: 'Kit', kind: 'person', aliases: [] },
  { id: 'pip', name: 'Pip', kind: 'pet', aliases: [] }
]
// Deliberately offshore. No actual homes.
const home = { place: 'Acorn Quay', latitude: 38.1, longitude: -29.8 }
const bay = { place: 'Lantern Bay', latitude: 39.2, longitude: -30.2 }

export const photos = [
  ['a', '04T18:10:00', home, ['ivy', 'kit']],
  ['a', '05T10:11:00', bay, ['ivy']],
  ['a', '05T10:11:02', bay, ['ivy']],
  ['a', '05T10:11:04', bay, ['ivy']],
  ['b', '05T10:14:00', home, ['pip']],
  ['b', '06T10:32:00', home, ['kit']],
  ['a', '06T15:40:00', bay, ['ivy', 'pip']],
  ['a', '07T09:00:00', home, ['ivy', 'kit', 'pip']],
  ['b', '06T15:44:00', bay, ['ivy', 'kit']]
].map(([camera, stamp, site, people], i) => ({
  id: 'frame-' + i, file: 'frame-' + i + '.png', camera, ...site,
  takenAt: '2026-09-' + stamp + 'Z', members: people, pet: people.every(id => id === 'pip'),
  event: site === bay ? 'trip' : 'home-' + stamp.slice(0, 2),
  series: i >= 1 && i <= 3 ? 'lookout' : null, late: i === 8
}))

function uint(n) {
  const b = Buffer.alloc(4)
  b.writeUInt32BE(n >>> 0)
  return b
}
function chunk(type, bytes) {
  const contents = Buffer.concat([Buffer.from(type), bytes])
  let crc = -1
  for (const byte of contents) {
    crc ^= byte
    for (let j = 0; j < 8; j++) crc = (crc >>> 1) ^ (crc & 1 ? 0xedb88320 : 0)
  }
  return Buffer.concat([uint(bytes.length), contents, uint(~crc)])
}

// Postcards in six layers. Each row has a PNG filter byte, then packed RGB.
export function draw(photo) {
  const w = 960, h = 640, stride = w * 3 + 1
  const pixels = Buffer.alloc(h * stride)
  const frame = Number(photo.id.split('-')[1])
  const away = photo.event === 'trip'
  const dusk = frame === 0 || photo.late
  function rect(x, y, width, height, color) {
    const ink = Buffer.from([color >> 16, color >> 8, color])
    const left = Math.max(0, Math.round(x)), right = Math.min(w, Math.round(x + width))
    if (left >= right) return
    for (let j = Math.max(0, Math.round(y)); j < Math.min(h, Math.round(y + height)); j++) {
      const row = j * stride + 1
      pixels.fill(ink, row + left * 3, row + right * 3)
    }
  }
  function oval(x, y, a, b, color) {
    for (let j = -b; j <= b; j++) {
      const dx = a * Math.sqrt(1 - (j / b) ** 2)
      rect(x - dx, y + j, 2 * dx, 1, color)
    }
  }
  const dark = 0x173b40, cream = 0xffefcf, orange = 0xe45b37
  rect(0, 0, w, h, dusk ? 0xf1a088 : 0x9fd9e0)
  oval(dusk ? 300 : 717, dusk ? 236 : 129, 68, 68, 0xffdc79)
  for (const [x, y] of [[100, 145], [390, 70], [910, 230]]) {
    oval(x, y, 80, 14, cream)
    oval(x - 15, y - 10, 34, 20, cream)
  }
  oval(180, 400, 390, 172, 0x5ca39a)
  oval(900, 400, 410, 128, 0x377c7c)
  rect(0, 355, w, 285, away ? 0x18849b : 0x85b268)
  if (away) {
    for (let i = 0; i < 69; i++) rect(i * 157 % w, 363 + i * 19 % 151, 16 + i % 31, 3, 0x9bdad7)
    rect(130, 176, 57, 178, cream)
    for (let y = 185; y < 350; y += 69) rect(130, y, 57, 31, orange)
    rect(120, 157, 77, 26, dark)
    rect(144, 130, 31, 27, 0xffdc79)
    oval(156, 354, 124, 26, dark)
  } else {
    rect(70, 260, 212, 158, cream)
    for (let j = 0; j < 101; j++) rect(176 - j * 1.24, 164 + j, j * 2.48, 1, orange)
    rect(108, 300, 58, 118, dark)
    rect(200, 300, 48, 52, 0x398086)
    rect(819, 258, 22, 185, dark)
    oval(830, 230, 82, 123, 0x2a7660)
  }
  oval(481, 685, 870, 201, away ? 0xf0cb84 : 0x488463)
  photo.members.forEach((id, i) => {
    const x = 482 + (i - (photo.members.length - 1) / 2) * 195 + (frame % 4) * 5
    oval(x, 584, 92, 12, 0x31716b)
    if (id === 'pip') {
      oval(x, 538, 52, 53, cream)
      oval(x, 479, 59, 52, cream)
      for (const side of [-1, 1]) oval(x + side * 53, 472, 19, 41, 0x9b5434)
      oval(x, 494, 11, 8, dark)
      rect(x - 43, 514, 86, 12, orange)
    } else {
      const skin = id === 'ivy' ? 0xa96447 : 0xfbb689
      const top = id === 'ivy' ? orange : 0xffc448
      for (const side of [-1, 1]) rect(x + side * 31 - 17, 472, 34, 112, dark)
      oval(x, 446, 81, 102, top)
      oval(x, 326, 77, 77, dark)
      oval(x, 337, 66, 65, skin)
      oval(x - 19, 282, 57, 21, dark)
      oval(x, 362, 14, 8, dark)
      oval(x, 357, 16, 8, skin)
      oval(x + 78, 397 - frame * 4, 17, 25, skin)
    }
    for (const side of [-1, 1]) oval(x + side * 22, id === 'pip' ? 469 : 335, 5, 7, dark)
  })
  return Buffer.concat([
    Buffer.from('89504e470d0a1a0a', 'hex'),
    chunk('IHDR', Buffer.concat([uint(w), uint(h), Buffer.from([8, 2, 0, 0, 0])])),
    chunk('IDAT', deflateSync(pixels)), chunk('IEND', Buffer.alloc(0))
  ])
}

export function generate(dir) {
  mkdirSync(dir, { mode: 0o700 })
  for (const p of photos) writeFileSync(join(dir, p.file), draw(p), { flag: 'wx' })
  writeFileSync(join(dir, 'weekend.json'), JSON.stringify({ members, photos }, null, 2), { flag: 'wx' })
}
if (process.argv[1] && existsSync(process.argv[1]) && import.meta.url === pathToFileURL(realpathSync(process.argv[1])).href) {
  if (process.argv.length !== 3) throw Error('Supply a new output directory')
  generate(process.argv[2])
}
