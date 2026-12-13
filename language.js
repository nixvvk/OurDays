// English is the default even on a Ukrainian device. Only an explicit
// selection changes it. Shared links to the Ukrainian page always work.
(() => {
  const preference = 'ourdays.website.language'
  const current = document.documentElement.lang
  const onHome = location.pathname.endsWith('/')
  try {
    if (onHome && current === 'en' && localStorage.getItem(preference) === 'uk') {
      location.replace('uk.html' + location.search + location.hash)
      return
    }
  } catch { /* The language links also work with browser storage blocked. */ }

  document.addEventListener('DOMContentLoaded', () => {
    for (const link of document.querySelectorAll('.languages a')) {
      link.addEventListener('click', event => {
        if (event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return
        if (link.lang === current) event.preventDefault()
        try { localStorage.setItem(preference, link.lang) } catch {}
        link.hash = location.hash
      })
    }
  })
})()
