const textToggle = $('textToggle')
const textPanel = $('textPanel')
const textLines = $('textLines')
const cueUrl = j => book === 'king' && numbers[j] >= 460 && numbers[j] <= 620
  ? '/cues/' + numbers[j] + '.json' : null
let cues = []
let activeLine = -1
let textRequest = 0

async function readCues(j, store = false) {
  const url = cueUrl(j)
  if (!url) return []
  const cached = cache && await cache.match(url)
  const response = cached || await fetch(url)
  if (!response.ok) throw Error('Текст недоступен')
  const rows = await response.json()
  if (!cached && store && cache && local(j)) {
    await cache.put(url, Response.json(rows)).catch(() => {})
  }
  return rows
}

function centerLine() {
  const line = textLines.children[activeLine]
  if (!line || textPanel.hidden) return
  const y = (textPanel.clientHeight - line.offsetHeight) / 2 - line.offsetTop
  textLines.style.transform = 'translateY(' + y + 'px)'
}

function highlightLine(seconds) {
  if (textPanel.hidden || !cues.length) return
  let left = 0, right = cues.length
  while (left + 1 < right) {
    const mid = Math.floor((left + right) / 2)
    if (cues[mid][0] <= seconds) left = mid
    else right = mid
  }
  if (left === activeLine) return
  textLines.children[activeLine]?.removeAttribute('aria-current')
  activeLine = left
  textLines.children[left].setAttribute('aria-current', 'true')
  centerLine()
}

async function refreshText() {
  const request = ++textRequest
  textToggle.hidden = !cueUrl(i)
  textPanel.hidden = textToggle.hidden || textToggle.getAttribute('aria-expanded') !== 'true'
  cues = []
  activeLine = -1
  textLines.replaceChildren()
  if (textPanel.hidden) return
  $('textStatus').textContent = 'Загружаю текст…'
  try {
    const rows = await readCues(i, local(i))
    if (request !== textRequest) return
    cues = rows
    $('textStatus').textContent = ''
    textLines.style.transition = 'none'
    textLines.replaceChildren(...rows.map(([time, text]) => {
      const line = document.createElement('p')
      line.textContent = text
      line.onclick = () => move(time)
      return line
    }))
    highlightLine(ready ? a.currentTime : target)
    requestAnimationFrame(() => { textLines.style.transition = '' })
  } catch {
    if (request === textRequest) $('textStatus').textContent = 'Текст недоступен. Открой суфлёр повторно при подключении к сети.'
  }
}

textToggle.onclick = () => {
  const open = textPanel.hidden
  textToggle.setAttribute('aria-expanded', String(open))
  textToggle.textContent = open ? 'Скрыть текст' : 'Текст главы'
  refreshText()
}
new ResizeObserver(centerLine).observe(textPanel)
a.addEventListener('seeked', () => highlightLine(a.currentTime))
