(() => {
  const button = document.querySelector('#copy-setup')
  const prompt = document.querySelector('#setup-prompt')
  const status = document.querySelector('#copy-status')
  const uk = document.documentElement.lang === 'uk'
  button.hidden = false
  button.addEventListener('click', async () => {
    try {
      await navigator.clipboard.writeText(prompt.textContent.trim())
      status.textContent = uk ? 'Скопійовано. Вставте запит у чат із помічником.' : 'Copied. Paste it into your assistant’s chat.'
    } catch {
      document.querySelector('#setup-details').open = true
      const range = document.createRange()
      range.selectNodeContents(prompt)
      const selection = window.getSelection()
      selection.removeAllRanges()
      selection.addRange(range)
      status.textContent = uk ? 'Скопіюйте виділений запит.' : 'Copy the selected prompt.'
    }
  })
})()
