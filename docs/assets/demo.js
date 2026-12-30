// Self-contained sample sessions. No shell, filesystem or provider access.
(() => {
  const demo = document.querySelector('#demo')
  const terminal = demo.querySelector('#terminal')
  const transcript = demo.querySelector('#transcript')
  const policy = demo.querySelector('#policy')
  const examples = demo.querySelectorAll('[data-example]')

  const edit = `<span class="prompt">❯</span> Use "world" for empty names in <span class="accent">@hello.py</span>

<span class="muted">╭─</span> Edit file
<span class="muted">│</span> <span class="accent">› hello.py</span>
<span class="muted">│</span> <span class="minus">- return f"Hello, {name}!"</span>
<span class="muted">│</span> <span class="plus">+ return f"Hello, {name or 'world'}!"</span>
<span class="muted">╰─</span> `

  const sessions = {
    edit: edit + `<span class="question">Allow? [y/a/N] <span class="input"></span></span>
<div class="choices"><button type="button" data-action="allow">Allow</button><button type="button" data-action="deny">Deny</button></div>`,
    review: `<span class="prompt">❯</span> <span class="accent">/review</span> Check the greeting tests in <span class="accent">@test_hello.py</span>

<span class="muted">› read  test_hello.py</span>

<span class="accent">test_hello.py:4</span>  Only a named guest is tested.
Add a test for the empty string to catch a missing fallback.

<span class="plus">+ assert greet("") == "Hello, world!"</span>`,
    code: `<span class="prompt">❯</span> <span class="accent">/code</span> const file = await tools.read({path: "hello.py"})
  return file.split("\\n").filter(line => line.startsWith("def "))

<span class="muted">› code → read  {"path":"hello.py"}</span>

<span class="plus">["def greet(name):","def main():"]</span>`
  }

  function show(example) {
    for (const button of examples) {
      button.setAttribute('aria-pressed', String(button.dataset.example === example))
    }
    transcript.innerHTML = sessions[example]
    policy.textContent = example === 'review' ? 'read only' : 'ask before changes'
  }

  function answer(allow, all = false) {
    const result = allow
      ? `<span class="plus">${all ? 'Allowed for this prompt' : 'Allowed once'}</span> · Updated hello.py`
      : '<span class="muted">Denied · No files changed</span>'
    transcript.innerHTML = edit + result +
      '\n<div class="choices"><button type="button" data-action="replay">Replay</button></div>'
    transcript.querySelector('button').focus({ preventScroll: true })
  }

  for (const button of examples) {
    button.addEventListener('click', () => show(button.dataset.example))
  }
  transcript.addEventListener('click', event => {
    const action = event.target.dataset.action
    if (action === 'replay') {
      show('edit')
      terminal.focus({ preventScroll: true })
    } else if (action) answer(action === 'allow')
  })
  terminal.addEventListener('keydown', event => {
    if (event.target !== terminal || event.repeat || event.altKey || event.ctrlKey || event.metaKey) return
    const key = event.key.toLowerCase()
    const input = transcript.querySelector('.input')
    if (!input || !['y', 'a', 'n', 'enter', 'backspace'].includes(key)) return
    event.preventDefault()
    if (key === 'enter') answer(['y', 'a'].includes(input.textContent), input.textContent === 'a')
    else input.textContent = key === 'backspace' ? '' : key
  })
  show('edit')
})()
