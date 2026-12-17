'use strict'

const byId = id => document.getElementById(id)
const ukrainian = document.documentElement.lang === 'uk'
const film = byId('film'), video = film.querySelector('video')
byId('watch').addEventListener('click', event => {
  if (!film.showModal || event.metaKey || event.ctrlKey || event.shiftKey) return
  event.preventDefault()
  film.showModal()
  video.play().catch(() => {}) // Keep native controls available if playback requires a second click.
})
film.addEventListener('close', () => { video.pause() })
film.addEventListener('click', event => { if (event.target === film) film.close() })
byId('try-next').addEventListener('click', () => { video.pause(); film.close() })
function revealAnswer() {
  const answer = byId(location.hash.slice(1))
  if (answer?.matches('details')) answer.open = true
}
for (const link of document.querySelectorAll('a[href="#install"],a[href="#tv-setup"]')) {
  link.onclick = () => { byId(link.hash.slice(1)).open = true }
}
addEventListener('hashchange', revealAnswer)
revealAnswer()

// Two views of the same fictional collection. No files are read from the visitor.
const archiveSwitch = byId('archive-switch')
const timelineNote = byId('archive-note').textContent
const sourceNote = ukrainian
  ? 'Фото з пляжу на двох телефонах, а з походу досі на диску. Виберіть «Після», щоб побачити, як альбом їх упорядкує.'
  : 'The beach photos are on two phones. The camping trip is still on a drive. Choose After to see where they go.'
function showArchive() {
  const before = archiveSwitch.querySelector('input:checked').value === 'sources'
  byId('combine').hidden = !before
  byId('sources').hidden = !before
  byId('years').hidden = before
  byId('archive-note').textContent = before ? sourceNote : timelineNote
}
archiveSwitch.querySelector('[value="sources"]').checked = true
byId('combine').onclick = () => {
  const after = archiveSwitch.querySelector('[value="years"]')
  after.checked = true
  showArchive()
  after.focus({preventScroll:true})
  archiveSwitch.scrollIntoView({block:'start'})
}
archiveSwitch.onchange = showArchive
archiveSwitch.hidden = false
showArchive()

// A self-contained, illustrated walkthrough. No file picker, account or backend.
const sources = [
  [ukrainian ? 'Мама' : 'Mum', 'Apple Photos', ['coffee', 'ice', 'ride']],
  [ukrainian ? 'Тато' : 'Dad', 'Google Takeout', ['shell', 'tiles', 'spin']]
]
const labels = ukrainian ? {
  coffee:'Кава в кав’ярні', ice:'Лія їсть морозиво', ride:'Тато катає Лію на спині',
  shell:'Лія показує мушлю', tiles:'Біло-блакитні кахлі', spin:'Мама й Лія танцюють',
  family:'Лія з мамою й татом'
} : {
  coffee:'Coffee at the café', ice:'Lia eating ice cream', ride:'Lia riding on Dad’s back',
  shell:'Lia showing a seashell', tiles:'Blue and white tiles', spin:'Mum and Lia dancing',
  family:'Lia with both parents'
}
const matches = ['ice', 'shell', 'ride', 'spin']
const board = byId('board'), next = byId('next'), back = byId('back'), hint = byId('hint')
let step = 0, selected = new Set(matches)
const watchPicks = byId('watch-picks')
function previewOnTV(ids) {
  byId('tv').dispatchEvent(new CustomEvent('sample-trip', {detail:[...ids, 'family']}))
}
watchPicks.onclick = () => previewOnTV(selected)
const sizes = {family:[1250,833]}
const photo = id => {
  const [w,h] = sizes[id] || [688,456]
  return '<img src="trip/'+id+'.jpg" alt="'+labels[id]+'" width="'+w+'" height="'+h+'" loading="lazy" decoding="async">'
}
const countText = count => count + (ukrainian ? ' фото' : count === 1 ? ' photo' : ' photos')
const steps = ukrainian ? [
  ['Виберіть людину.', 'Бабуся хоче побачити, як Лія провела день на пляжі. Мама й тато вибирають Лію кожен у своїй медіатеці. Our Days знаходить фото за наявними позначками.', 'Знайти фото Лії', 'Усі фото вигадані. Встановлювати застосунок чи входити в обліковий запис не потрібно.'],
  ['Перевірте добірку.', 'Фото кави й кахлів не потрапили до добірки. Кожен із батьків сам вибирає, чим поділитися. Натисніть на позначений знімок, щоб прибрати його, і ще раз, щоб повернути.', '', 'До альбому потраплять лише позначені фото.'],
  ['Усі фото з поїздки разом.', 'Our Days об’єднує фото за датою й місцем. І тут подруга Мая надсилає в родинний чат той єдиний кадр, де всі троє разом. Збережіть його й додайте до подорожі.', 'Додати фото від Маї', 'Коли отримаєте ще знімки, натисніть «Додати фото» у своєму альбомі.'],
  ['Можна надсилати бабусі.', 'Завантажте фото з подорожі одним ZIP-архівом і надішліть його у звичному чаті. Бабуся отримає знімки без реєстрації й доступу до решти альбому.', '', 'Спробуйте завантажити архів із цими вигаданими фото.']
] : [
  ['Start with a person.', 'Grandma wants to see Lia’s day at the beach. Mum and Dad each choose Lia in their own library. Our Days uses the names already on their photos.', 'Find photos of Lia', 'Sample photos only. No installation or sign-in.'],
  ['Check the matches.', 'The coffee and tiles stay behind. Each parent decides what to send. Tap a checked picture to leave it out, or tap again to put it back.', '', 'Only the checked pictures go into this trip.'],
  ['One trip, already sorted.', 'Our Days groups the picks by date and place. Then Maya sends the one photo with all three of them in the family chat. Save it and add it to the trip.', 'Add Maya’s photo', 'In your album, use Add photos for late arrivals.'],
  ['Ready for Grandma.', 'Download the trip as one ZIP and send it in your usual chat. Grandma gets the photos without needing an account or access to the rest of the album.', '', 'Try the download with these fictional photos.']
]
function tile(id) {
  if (step === 0) return '<div class="tile">'+photo(id)+'</div>'
  if (!matches.includes(id)) return '<div class="tile excluded">'+photo(id)+'</div>'
  return '<button class="tile pick" type="button" aria-pressed="'+selected.has(id)+'" data-pick="'+id+'">'+photo(id)+'<span aria-hidden="true"></span></button>'
}
function updateButtons() {
  next.disabled = step === 1 && selected.size === 0
  next.textContent = steps[step][2]
  if (step === 1) next.textContent = (ukrainian ? 'Додати ' : 'Add ') + countText(selected.size)
  if (step === 3) next.textContent = (ukrainian ? 'Завантажити ' : 'Download ') + countText(selected.size+1)+' (.zip)'
  hint.textContent = next.disabled
    ? (ukrainian ? 'Щоб продовжити, виберіть хоча б одне фото.' : 'Choose at least one photo to continue.')
    : steps[step][3]
}
function render(moveFocus=false) {
  const [title,copy] = steps[step]
  byId('counter').textContent = '·  '+(step+1)+' / 4'
  byId('step-title').textContent = title
  byId('step-copy').textContent = copy
  back.hidden = step === 0
  watchPicks.hidden = step !== 3 || byId('remote').hidden
  back.textContent = step === 3 ? (ukrainian ? 'Спочатку' : 'Start over') : (ukrainian ? 'Назад' : 'Back')
  updateButtons()
  if (step < 2) {
    board.innerHTML = sources.map(([person,library,ids]) =>
      '<div class="library"><h3>'+person+' <span>· '+library+'</span></h3><div class="tiles">'+ids.map(tile).join('')+'</div></div>').join('')
    board.querySelectorAll('button.pick').forEach(button => button.onclick = () => {
      const id = button.dataset.pick
      if (selected.has(id)) selected.delete(id)
      else selected.add(id)
      button.setAttribute('aria-pressed', String(selected.has(id)))
      updateButtons()
    })
  } else {
    const picks = matches.filter(id => selected.has(id))
    const total = picks.length + (step===3 ? 1 : 0)
    const place = ukrainian ? 'Кашкайш, Португалія' : 'Cascais, Portugal'
    const date = ukrainian ? '14 червня' : '14 June'
    const sender = ukrainian ? 'Мая · Родинний чат' : 'Maya · Family chat'
    const message = ukrainian ? 'А в мене є фото, де ви всі троє!' : 'Got one of all three of you!'
    board.innerHTML = '<div class="event"><h3>'+place+' <span>'+date+' · '+countText(total)+'</span></h3>'+
      '<div class="gallery stage'+step+' n'+picks.length+'">'+(step===3?photo('family'):'')+picks.map(photo).join('')+'</div>'+
      (step === 2 ? '<div class="message"><img alt="" src="trip/maya.jpg" width="132" height="88" loading="lazy" decoding="async"><div><strong>'+sender+'</strong><br>'+message+'</div>'+photo('family')+'</div>' : '')+'</div>'
  }
  if (moveFocus) {
    byId('step-title').focus({preventScroll:true})
    const rect = byId('demo').getBoundingClientRect()
    if (rect.top < -5 || rect.bottom > innerHeight) byId('how').scrollIntoView({block:'start'})
  }
}
back.onclick = () => {
  if (step === 3) previewOnTV(matches)
  if (step===3 || step===1) { selected = new Set(matches); step = 0 }
  else step--
  render(true)
}
next.onclick = async () => {
  if (step < 3) { step++; render(true); return }
  next.disabled = back.disabled = true
  hint.textContent = ukrainian ? 'Готуємо ZIP-архів…' : 'Preparing the sample ZIP…'
  try {
    const file = await archive([...matches.filter(id=>selected.has(id)), 'family'])
    const url = URL.createObjectURL(file)
    const a = document.createElement('a')
    a.href = url
    a.download = ukrainian ? 'Кашкайш-приклад.zip' : 'Cascais-sample.zip'
    document.body.append(a)
    a.click()
    a.remove()
    setTimeout(() => URL.revokeObjectURL(url), 60000)
    hint.innerHTML = ukrainian
      ? 'Архів готовий. <a href="#downloads">Спробуйте зі своїми фото →</a>'
      : 'Sample ZIP prepared. <a href="#downloads">Try your own weekend →</a>'
  } catch {
    hint.textContent = ukrainian
      ? 'Не вдалося завантажити фото. Перевірте з’єднання та спробуйте ще раз.'
      : 'Couldn’t load the sample images. Check your connection and try again.'
  } finally { next.disabled = back.disabled = false }
}
render()
byId('demo').hidden = false

// A small stored ZIP for these fixed JPEGs. Use the same images already served by this page.
function crc32(bytes) {
  let n = -1
  for (const byte of bytes) {
    n ^= byte
    for (let bit = 0; bit < 8; bit++) n = (n >>> 1) ^ ((n & 1) ? 0xedb88320 : 0)
  }
  return (n ^ -1) >>> 0
}
function u16(n) { return [n & 255, (n >>> 8) & 255] }
function u32(n) { return [...u16(n), ...u16(n >>> 16)] }
async function archive(ids) {
  const entries = await Promise.all(ids.map(async id => {
    const response = await fetch('trip/'+id+'.jpg', {cache:'force-cache'})
    if (!response.ok) throw Error()
    const bytes = new Uint8Array(await response.arrayBuffer())
    if (bytes[0] !== 255 || bytes[1] !== 216) throw Error()
    return {id,bytes}
  }))
  const records = [], central = []
  let offset = 0
  entries.forEach(({id,bytes},i) => {
    const name = new TextEncoder().encode('0'+(i+1)+'-'+id+'.jpg')
    const fields = [...u16(20),...u16(0),...u16(0),...u16(0x6000),...u16(0x5cce),
      ...u32(crc32(bytes)),...u32(bytes.length),...u32(bytes.length),...u16(name.length),...u16(0)]
    const local = new Uint8Array([...u32(0x04034b50),...fields,...name])
    records.push(local,bytes)
    central.push(...u32(0x02014b50),...u16(20),...fields,...u16(0),...u16(0),...u16(0),...u32(0),...u32(offset),...name)
    offset += local.length + bytes.length
  })
  const end = [...u32(0x06054b50),...u32(0),...u16(ids.length),...u16(ids.length),...u32(central.length),...u32(offset),...u16(0)]
  return new Blob([...records,new Uint8Array(central),new Uint8Array(end)],{type:'application/zip'})
}
