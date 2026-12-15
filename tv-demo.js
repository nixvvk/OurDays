// A browser preview using just the five fictional trip pictures.
(() => {
  const section = document.getElementById('tv')
  const preview = section.querySelector('.tv-preview')
  const room = preview.querySelector('.tv-room')
  const screen = document.getElementById('tv-slides')
  const remote = document.getElementById('remote')
  const play = remote.querySelector('.play')
  const expand = remote.querySelector('.expand')
  const zoom = document.getElementById('enlarged')
  const filters = document.getElementById('tv-filters')
  const uk = document.documentElement.lang === 'uk'
  const playLabel = play.querySelector('span').textContent
  const frames = [
    {id:'spin', mum:true, w:688, h:456, alt:screen.firstElementChild.alt},
    {id:'ride', dad:true, w:688, h:456, alt:uk ? 'Тато катає Лію на спині' : 'Lia riding on Dad’s back'},
    {id:'shell', w:688, h:456, alt:uk ? 'Лія показує мушлю' : 'Lia showing a seashell'},
    {id:'ice', w:688, h:456, alt:uk ? 'Лія їсть морозиво' : 'Lia eating ice cream'},
    {id:'family', mum:true, dad:true, w:1250, h:833, alt:uk ? 'Лія з мамою й татом на пляжі' : 'Lia with both parents on the beach'}
  ]
  for (const [i, frame] of frames.entries()) {
    const img = i === 0 ? screen.firstElementChild : new Image()
    if (i) {
      img.loading = 'lazy'
      img.decoding = 'async'
      img.width = frame.w
      img.height = frame.h
      img.src = 'trip/' + frame.id + '.jpg'
      img.alt = frame.alt
      screen.append(img)
    }
    img.dataset.photo = frame.id
  }
  let trip = frames, slides = trip, index = 0, timer = null
  function display() {
    const current = slides[index]
    for (const img of screen.children) {
      img.setAttribute('aria-hidden', String(img.dataset.photo !== current.id))
    }
    remote.querySelector('.position').textContent = (index + 1) + ' / ' + slides.length
    // Announce manual changes without interrupting a screen reader every six seconds.
    const status = document.getElementById('tv-status')
    const count = uk ? 'Фото ' + (index + 1) + ' із ' + slides.length : 'Photo ' + (index + 1) + ' of ' + slides.length
    status.textContent = timer ? '' : current.alt + '. ' + count
    for (const control of remote.querySelectorAll('button:not(.expand)')) {
      control.disabled = slides.length === 1
    }
  }
  function playback(on) {
    clearInterval(timer)
    timer = on && slides.length > 1 ? setInterval(() => advance(1), 6000) : null
    play.querySelector('span').textContent = timer ? (uk ? 'Пауза' : 'Pause') : playLabel
    play.querySelector('path').setAttribute('d', timer ? 'M5 4h5v16H5zM14 4h5v16h-5z' : 'M6 4v16l13-8z')
    display()
  }
  function advance(delta) {
    index = (index + delta + slides.length) % slides.length
    display()
  }
  function stepBy(delta) {
    playback(false)
    advance(delta)
  }
  function select(person) {
    slides = person === 'everyone' ? trip : trip.filter(frame => frame[person])
    index = 0
    playback(false)
  }
  filters.addEventListener('change', event => select(event.target.value))
  section.addEventListener('sample-trip', event => {
    trip = frames.filter(frame => event.detail.includes(frame.id))
    filters.querySelector('input[value="everyone"]').checked = true
    select('everyone')
  })
  play.onclick = () => playback(!timer)
  remote.querySelector('.rewind').onclick = () => stepBy(-1)
  remote.querySelector('.forward').onclick = () => stepBy(1)
  function stepKeys(event) {
    if (!['ArrowRight','ArrowLeft'].includes(event.key)) return
    event.preventDefault()
    stepBy(event.key === 'ArrowRight' ? 1 : -1)
  }
  remote.addEventListener('keydown', stepKeys)
  zoom.addEventListener('keydown', event => {
    if (remote.contains(event.target)) return
    stepKeys(event)
  })
  expand.hidden = !zoom.showModal
  expand.onclick = () => {
    zoom.append(screen, remote)
    expand.hidden = true
    zoom.showModal()
    if (!play.disabled) play.focus()
  }
  zoom.addEventListener('close', () => {
    playback(false)
    room.append(screen)
    preview.append(remote)
    expand.hidden = false
    expand.focus({preventScroll:true})
  })
  zoom.addEventListener('click', event => { if (event.target === zoom) zoom.close() })
  document.addEventListener('visibilitychange', () => { if (document.hidden) playback(false) })
  document.getElementById('film').addEventListener('play', () => playback(false), true)
  if ('IntersectionObserver' in window) {
    new IntersectionObserver(([entry]) => {
      if (!entry.isIntersecting && !zoom.open && timer) playback(false)
    }).observe(preview)
  }
  display()
  remote.hidden = filters.hidden = false
})()
