const byId = id => document.getElementById(id)
const message = text => { byId("status").textContent = text }
const player = new Audio()
const article = byId("text")
const pages = byId("pages")
const play = byId("play")
const nav = document.querySelector("nav")
let doc, base, seq, epoch, page, clip, selected
let generation = 0
let playing = false
let started = false
let finished = false
let writes = Promise.resolve()

async function request(path, data) {
  const pdf = data instanceof File
  const response = await fetch(path, data === undefined ? {} : {
    method: "POST",
    headers: {"Content-Type": pdf ? "application/pdf" : "application/json"},
    body: pdf ? data : JSON.stringify(data)
  })
  if (!response.ok) throw Error((await response.json()).code || response.statusText)
  return response.status === 204 ? null : response.json()
}

function post(route, data) {
  const path = base + route
  const result = writes.then(() => request(path, data))
  writes = result.catch(error => message(error.message))
  return result
}

function setPlaying(value) {
  playing = value
  play.textContent = value ? "Pause" : "Play"
  if (!value) player.pause()
}

function clearClip() {
  player.onended = null
  player.pause()
  if (clip) URL.revokeObjectURL(clip)
  clip = null
}

function fail(error) {
  setPlaying(false)
  message(error.message)
}

function showPage(data) {
  page = data
  pages.value = page.number
  article.replaceChildren()
  byId("selection").hidden = true
  let previous, paragraph
  for (const sentence of page.sentences) {
    if (sentence.paragraph !== previous) {
      paragraph = document.createElement("p")
      article.append(paragraph)
      previous = sentence.paragraph
    }
    const span = document.createElement("span")
    span.dataset.seq = sentence.seq
    span.textContent = sentence.raw_text
    paragraph.append(span, " ")
  }
}

async function highlight(token) {
  const target = doc.pages.find(p => p.first_seq !== null && seq >= p.first_seq && seq < p.first_seq + p.sentence_count)
  if (!target) return false
  if (page?.number !== target.number) {
    const data = await request(base + "/pages/" + target.number)
    if (generation !== token) return false
    showPage(data)
  }
  article.querySelector("[aria-current]")?.removeAttribute("aria-current")
  const span = article.querySelector('[data-seq="' + seq + '"]')
  span.setAttribute("aria-current", "true")
  const bounds = span.getBoundingClientRect()
  if (bounds.top < nav.getBoundingClientRect().bottom || bounds.bottom > innerHeight) span.scrollIntoView({block: "center"})
  byId("heading").disabled = !doc.headings.some(h => h.start_seq > seq)
  return true
}

async function listen(token) {
  while (token === generation && playing) {
    if (!await highlight(token)) {
      if (token === generation) {
        setPlaying(false)
        finished = true
        seq = Number(article.querySelector("[aria-current]").dataset.seq)
        message("End of document.")
      }
      return
    }
    if (token !== generation) return
    const current = seq
    const response = await fetch(base + "/sentences/" + current + "/audio")
    if (token !== generation) return
    if (response.status === 204 || response.status === 503) {
      if (response.status === 503) message("Voice failed. Skipping sentence " + current + ".")
      seq++
      continue
    }
    if (!response.ok) throw Error("Could not load audio.")
    const audio = await response.blob()
    if (token !== generation) return
    clip = URL.createObjectURL(audio)
    player.src = clip
    player.onended = async () => {
      if (generation !== token) return
      clearClip()
      try {
        await post("/played", {seq: current, epoch})
        if (generation !== token) return
        seq = current + 1
        await listen(token)
      } catch (error) {
        if (generation === token) fail(error)
      }
    }
    await startClip(token)
    return
  }
}

async function startClip(token) {
  await player.play()
  if (generation !== token) return
  started = true
  byId("flag").disabled = false
  message("Listening on page " + page.label + ".")
}

async function jump(target, autoplay = playing) {
  const token = ++generation
  clearClip()
  setPlaying(autoplay)
  finished = false
  byId("flag").disabled = true
  seq = target
  message("Preparing audio…")
  try {
    const result = await post("/seek", {seq})
    if (token !== generation) return
    epoch = result.epoch
    if (playing) await listen(token)
    else if (await highlight(token)) {
      byId("flag").disabled = !started
      message("Ready on page " + page.label + ".")
    }
  } catch (error) {
    if (token === generation) fail(error)
  }
}

async function openDocument(id) {
  ++generation
  clearClip()
  setPlaying(false)
  const token = generation
  const path = "/documents/" + id
  const metadata = await request(path)
  if (token !== generation) return
  started = false
  base = path
  doc = metadata
  localStorage.setItem("readback", id)
  byId("title").textContent = doc.title
  pages.replaceChildren()
  for (const p of doc.pages) {
    const option = new Option("Page " + p.label, p.number)
    option.disabled = !p.sentence_count
    pages.add(option)
  }
  page = null
  byId("title").hidden = false
  byId("controls").hidden = false
  byId("reader").hidden = false
  await jump(doc.resume_seq, false)
}

async function load(data) {
  message("Importing…")
  try {
    const result = await request("/documents", data)
    await openDocument(result.document_id)
  } catch (error) {
    fail(error)
  }
}

play.onclick = () => {
  if (playing) {
    if (!clip) ++generation
    setPlaying(false)
    message("Paused.")
  } else if (clip) {
    setPlaying(true)
    startClip(generation).catch(fail)
  } else {
    jump(finished ? doc.default_start_seq : seq, true)
  }
}
pages.onchange = () => jump(doc.pages[Number(pages.value) - 1].first_seq)
byId("heading").onclick = () => {
  const next = doc.headings.find(h => h.start_seq > seq)
  if (next) jump(next.start_seq)
}
byId("pick").onclick = () => byId("pdf").click()
byId("pdf").onchange = event => {
  if (event.target.files.length) load(event.target.files[0])
  event.target.value = ""
}
byId("importer").onsubmit = event => {
  event.preventDefault()
  load({url: byId("url").value})
}

async function flag(data) {
  try {
    const result = await post("/flags", data)
    message("Flag saved for sentences " + result.start_seq + "–" + result.end_seq + ".")
    getSelection().removeAllRanges()
    byId("selection").hidden = true
  } catch (error) {
    message(error.message)
  }
}

byId("flag").onclick = () => {
  if (started) flag({mode: "hotkey", seq})
}
document.onkeydown = event => {
  if (event.key.toLowerCase() !== "c" || event.repeat || event.ctrlKey || event.metaKey || event.altKey) return
  if (!event.target.closest("input, textarea, select, [contenteditable]")) byId("flag").click()
}
article.ondblclick = event => {
  getSelection().removeAllRanges()
  byId("selection").hidden = true
  if (event.target.dataset.seq) jump(Number(event.target.dataset.seq))
}
document.onselectionchange = () => {
  const selection = getSelection()
  if (selection.isCollapsed || !article.contains(selection.anchorNode) || !article.contains(selection.focusNode)) {
    byId("selection").hidden = true
    return
  }
  const range = selection.getRangeAt(0)
  const spans = [...article.querySelectorAll("[data-seq]")].filter(span => range.intersectsNode(span))
  if (!spans.length) return
  selected = {mode: "selection", start_seq: Number(spans[0].dataset.seq), end_seq: Number(spans.at(-1).dataset.seq)}
  byId("selection").hidden = false
}
byId("selection").onmousedown = event => event.preventDefault()
byId("selection").onclick = () => flag(selected)
const saved = localStorage.getItem("readback")
if (saved) openDocument(saved).catch(fail)
