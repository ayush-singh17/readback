import React, { memo, useEffect, useLayoutEffect, useMemo, useRef, useState } from "react"
import {
  BookOpen, Check, ChevronDown, Download, FileText, Flag, List, LoaderCircle,
  Pause, Play, SkipForward, X
} from "lucide-react"
import { download, request } from "./api"
import { Player } from "./player"

function markRange(marked, { start_seq, end_seq }) {
  for (let seq = start_seq; seq <= end_seq; seq++) marked.add(seq)
  return marked
}

const Page = memo(function Page({ page, current, headings, flagged }) {
  const paragraphs = useMemo(() => {
    const groups = []
    for (const sentence of page.sentences) {
      if (groups.at(-1)?.[0].paragraph !== sentence.paragraph) groups.push([])
      groups.at(-1).push(sentence)
    }
    return groups
  }, [page])

  return <section className="sheet" aria-label={"Page " + page.label}>
    <div className="folio">Page {page.label}</div>
    {paragraphs.map(group => {
      const first = group[0]
      const heading = headings.get(first.seq)
      const Tag = heading && first.raw_text.toLowerCase().includes(heading.title.toLowerCase()) ? "h2" : "p"
      return <Tag key={first.seq}>
        {group.map(({ seq, raw_text }) => <React.Fragment key={seq}>
          <span data-seq={seq} data-flagged={flagged.has(seq) || undefined}
            aria-current={seq === current ? "true" : undefined}>{raw_text}</span>{" "}
        </React.Fragment>)}
      </Tag>
    })}
  </section>
})

function selectedRange(article) {
  const selection = window.getSelection()
  if (!selection.rangeCount || selection.isCollapsed || !selection.toString().trim()) return null
  const range = selection.getRangeAt(0)
  if (!article.contains(range.commonAncestorContainer)) return null
  const node = range.commonAncestorContainer
  const parent = node.nodeType === Node.TEXT_NODE ? node.parentElement : node
  const sentence = parent.closest("[data-seq]")
  const spans = sentence ? [sentence] :
    [...range.cloneContents().querySelectorAll("[data-seq]")].filter(span => span.textContent.trim())
  if (!spans.length) return null
  return { start_seq: Number(spans[0].dataset.seq), end_seq: Number(spans.at(-1).dataset.seq) }
}

export default function Reader({ doc, busy, message, notify }) {
  const article = useRef(null)
  const [state, setState] = useState({ seq: doc.resume_seq, playing: false, started: false })
  const [player] = useState(() => new Player(doc, setState, notify))
  const [selection, setSelection] = useState(null)
  const [menu, setMenu] = useState(false)
  const [exporting, setExporting] = useState(null)
  const [flagged, setFlagged] = useState(() => doc.flags.reduce(markRange, new Set()))
  const [saving, setSaving] = useState(false)
  const { seq, playing, started } = state
  const headings = useMemo(() => new Map(doc.headings.map(h => [h.start_seq, h])), [doc])
  const page = doc.pages.findLast(p => p.sentences[0].seq <= seq)
  const next = doc.headings.find(h => h.start_seq > seq)
  const section = doc.headings.findLast(h => h.start_seq <= seq)

  useEffect(() => () => player.stop(), [player])

  useEffect(() => {
    if (busy && player.playing) player.pause()
  }, [busy, player])

  useLayoutEffect(() => {
    const pane = article.current
    const current = pane.querySelector('[aria-current="true"]')
    if (!current) return
    const view = pane.getBoundingClientRect()
    const bounds = current.getBoundingClientRect()
    if (bounds.top < view.top + 24 || bounds.bottom > view.bottom - 24 || !started) {
      current.scrollIntoView({ block: "center" })
    }
  }, [seq, started, playing])

  useEffect(() => {
    const changed = () => setSelection(selectedRange(article.current))
    document.addEventListener("selectionchange", changed)
    return () => document.removeEventListener("selectionchange", changed)
  }, [])

  function clearSelection() {
    window.getSelection().removeAllRanges()
    setSelection(null)
  }

  function jump(target, autoplay) {
    if (busy) return
    clearSelection()
    setMenu(false)
    player.seek(target, autoplay)
  }

  async function flag(range) {
    if (busy || saving) return
    setSaving(true)
    const data = range ? { mode: "selection", ...range } : { mode: "hotkey", seq }
    try {
      const response = await player.post("/flags", data, request)
      const saved = await response.json()
      setFlagged(previous => markRange(new Set(previous), saved))
      if (range) clearSelection()
      notify(response.status === 200 ? "Flag saved, already in your notes" : "Flag saved")
    } catch (error) {
      notify(error.message)
    } finally {
      setSaving(false)
    }
  }

  useEffect(() => {
    function shortcut(event) {
      if (event.key === "Escape") setMenu(false)
      if (event.isComposing || event.key.toLowerCase() !== "c" || event.ctrlKey || event.metaKey || event.altKey || event.repeat) return
      if (event.target.closest("input, textarea, [contenteditable]")) return
      event.preventDefault()
      flag()
    }
    document.addEventListener("keydown", shortcut)
    return () => document.removeEventListener("keydown", shortcut)
  })

  async function exportNotes(format) {
    setExporting(format)
    notify("Preparing notes…")
    try {
      await player.pending
      await download(doc.path, format)
      notify("Notes downloaded")
      setMenu(false)
    } catch (error) {
      notify(error.message)
    } finally {
      setExporting(null)
    }
  }

  return <>
    <main className="workspace">
      <aside className={menu ? "open" : ""}>
        <div className="sidebar-title">
          <BookOpen />{doc.source_type === "pdf" ? "PDF" : "Article"} · {doc.pages.length} {doc.pages.length === 1 ? "page" : "pages"}
          <button className="mobile" aria-label="Close contents" onClick={() => setMenu(false)}><X /></button>
        </div>
        <h1>{doc.title}</h1>
        <nav aria-label="Contents">
          <h2>Contents</h2>
          {doc.headings.length ? doc.headings.map((heading, i) =>
            <button key={i} className={section === heading ? "active" : ""}
              onClick={() => jump(heading.start_seq)}>{heading.title}</button>) :
            doc.pages.map(p => <button key={p.number} className={page === p ? "active" : ""}
              onClick={() => jump(p.sentences[0].seq)}>Page {p.label}</button>)}
        </nav>
        <p className="hint">Double-click a sentence to play from there. Select text to add it to your notes.</p>
        <section className="exports">
          <h2>Study notes</h2>
          {["md", "pdf"].map(format =>
            <button key={format} onClick={() => exportNotes(format)} disabled={!!exporting || saving || busy}>
              <FileText />Export {format === "md" ? "Markdown" : "PDF"}
              {exporting === format ? <LoaderCircle className="spin" /> : <Download />}
            </button>)}
        </section>
      </aside>
      <article ref={article} tabIndex={0} aria-label="Document" onDoubleClick={event => {
        const target = event.target.closest("[data-seq]")
        if (target) jump(Number(target.dataset.seq), true)
      }}>
        {doc.pages.map(p => <Page key={p.number} page={p} current={p === page ? seq : null} headings={headings} flagged={flagged} />)}
      </article>
      {selection && <button className="add" disabled={saving} onMouseDown={event => event.preventDefault()}
        onClick={() => flag(selection)}><Flag />Add to Notes</button>}
    </main>
    <footer>
      <progress max={doc.count} value={seq + 1} aria-label="Reading position" />
      <div className="location">
        <button className="mobile" aria-label="Contents and export" aria-expanded={menu}
          onClick={() => setMenu(!menu)}><List /></button>
        <label className="jump">
          <select aria-label="Jump to page" value={page.sentences[0].seq} onChange={event => jump(Number(event.target.value))}>
            {doc.pages.map(p => <option key={p.number} value={p.sentences[0].seq}>Page {p.label}</option>)}
          </select>
          <ChevronDown />
        </label>
      </div>
      <div className="controls">
        <button className="play" disabled={busy} onClick={() => player.toggle()}>
          {playing ? <Pause fill="currentColor" /> : <Play fill="currentColor" />}{playing ? "Pause" : "Play"}
        </button>
        <button aria-label="Next heading" title="Next heading" disabled={!next || busy} onClick={() => jump(next.start_seq)}>
          <SkipForward /><span>Next heading</span>
        </button>
        <button aria-label="Flag" title="Flag current sentence (C)" disabled={saving || busy} onClick={() => flag()}>
          <Flag />Flag<kbd>C</kbd>
        </button>
      </div>
      <div role="status">
        {message.startsWith("Flag saved") && <Check />}
        {message || (playing ? "Playing" : started ? "Paused" : "Ready to play")}
      </div>
    </footer>
  </>
}
