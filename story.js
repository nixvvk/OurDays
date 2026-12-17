// The examples only change this page. No library, storage or network API.
(() => {
  const uk = document.documentElement.lang === 'uk'
  const years = document.getElementById('memory-years')
  const picture = document.getElementById('memory')
  const caption = document.getElementById('memory-caption')
  const memories = [...document.querySelectorAll('#years li')].reverse()
  const latest = {src:picture.src, alt:picture.alt, caption:caption.textContent}
  for (const [i, button] of [...years.children].entries()) {
    button.onclick = () => {
      const row = memories[i]
      const photo = i === memories.length - 1 ? latest : row.querySelector('img')
      picture.src = photo.src
      picture.alt = photo.alt
      caption.textContent = photo.caption || row.querySelector('div').firstChild.textContent.trim() + ', ' + button.textContent
      for (const entry of years.children) entry.setAttribute('aria-pressed', String(entry === button))
    }
  }
  years.hidden = false

  const burst = document.getElementById('burst')
  const grid = burst.querySelector('.burst-grid')
  const stack = document.getElementById('stack')
  const status = document.getElementById('cover-note')
  let cover = 6
  let expanded = true
  function redraw() {
    for (const [i, shot] of [...grid.children].entries()) {
      shot.hidden = !expanded && i !== cover
      shot.setAttribute('aria-pressed', String(i === cover))
      shot.setAttribute('aria-label', expanded
        ? (uk ? 'Обкладинка, кадр ' : 'Cover, frame ') + (i + 1)
        : (uk ? 'Показати всі кадри' : 'Show all frames'))
    }
    grid.classList.toggle('stacked', !expanded)
    stack.setAttribute('aria-expanded', String(expanded))
    stack.textContent = expanded
      ? (uk ? 'Зібрати 12 фото в стос' : 'Stack 12 photos')
      : (uk ? 'Показати всі 12 фото' : 'See all 12 photos')
    status.textContent = expanded
      ? (uk ? 'Обкладинка · кадр ' : 'Cover · frame ') + (cover + 1)
      : (uk ? 'Усі кадри збережено' : 'All 12 kept')
    document.getElementById('tv-slides').style.setProperty('--dog-x', grid.children[cover].style.getPropertyValue('--x'))
    document.getElementById('tv-slides').style.setProperty('--dog-y', grid.children[cover].style.getPropertyValue('--y'))
  }
  for (let i = 0; i < 12; i++) {
    const shot = document.createElement('button')
    shot.type = 'button'
    shot.className = 'shot'
    shot.style.setProperty('--x', i % 4 * 100 / 3 + '%')
    shot.style.setProperty('--y', Math.floor(i / 4) * 50 + '%')
    shot.onclick = () => {
      cover = i
      expanded = true
      redraw()
    }
    grid.append(shot)
  }
  stack.onclick = () => { expanded = !expanded; redraw() }
  redraw()
  burst.hidden = false
})()
