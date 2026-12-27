(() => {
  const tabs = document.querySelector('.tabs')
  const steps = [...tabs.querySelectorAll('button')]
  function select(step) {
    for (const button of steps) {
      button.setAttribute('aria-pressed', String(button === step))
      const panel = document.getElementById(button.getAttribute('aria-controls'))
      panel.setAttribute('aria-hidden', String(button !== step))
    }
  }
  for (const step of steps) step.addEventListener('click', () => select(step))
  select(steps[0])
  tabs.hidden = false

  for (const pre of document.querySelectorAll('pre')) {
    const code = pre.querySelector('code')
    const copy = document.createElement('button')
    copy.type = 'button'
    copy.className = 'copy'
    copy.textContent = 'copy'
    copy.setAttribute('aria-live', 'polite')
    pre.append(copy)
    let reset
    copy.addEventListener('click', async () => {
      clearTimeout(reset)
      try {
        await navigator.clipboard.writeText(code.textContent)
        copy.textContent = 'copied!'
      } catch {
        const range = document.createRange()
        range.selectNodeContents(code)
        const selection = window.getSelection()
        selection.removeAllRanges()
        selection.addRange(range)
        copy.textContent = 'selected'
      }
      reset = setTimeout(() => { copy.textContent = 'copy' }, 1800)
    })
  }
})()
