import React, { useEffect, useRef, useState } from "react"
import { createRoot } from "react-dom/client"
import { ArrowRight, FileUp, Link2, LoaderCircle, LockKeyhole, Upload } from "lucide-react"
import "@fontsource-variable/dm-sans"
import "@fontsource-variable/source-serif-4"
import { openDocument } from "./api"
import Reader from "./Reader"
import mark from "./mark.svg"
import book from "./book.svg"
import "./style.css"

function Importer({ compact, busy, open }) {
  const input = useRef(null)
  const [dragging, setDragging] = useState(false)

  function importArticle(event) {
    event.preventDefault()
    open({ url: event.currentTarget.elements.article.value.trim() })
  }

  return <form className={compact ? "importer compact" : "importer"} onSubmit={importArticle}>
    <input type="file" ref={input} hidden accept=".pdf,application/pdf" aria-label="PDF file"
      onChange={event => {
        const file = event.target.files[0]
        if (file) open(file)
        event.target.value = ""
      }} />
    <button type="button" className={dragging ? "pick dragging" : "pick"} disabled={busy}
      onClick={() => input.current.click()}
      onDragOver={event => { event.preventDefault(); setDragging(true) }}
      onDragLeave={() => setDragging(false)}
      onDrop={event => {
        event.preventDefault()
        setDragging(false)
        const file = event.dataTransfer.files[0]
        if (file) open(file)
      }}>
      {!compact && <img src={book} alt="" draggable="false" />}
      <span>{compact ? <FileUp /> : <Upload />} Open PDF</span>
      {!compact && <small>or drop a PDF here</small>}
    </button>
    <div className="divider">or</div>
    <label className="url">
      <Link2 />
      <input type="url" aria-label="Article URL" name="article" placeholder="Paste an article URL" required disabled={busy} />
    </label>
    <button className="import" disabled={busy}>Import <ArrowRight /></button>
  </form>
}

function App() {
  const [doc, setDoc] = useState(null)
  const [busy, setBusy] = useState(false)
  const [message, setMessage] = useState("")
  const [session, setSession] = useState(0)

  async function open(source) {
    if (busy) return
    setBusy(true)
    setMessage(typeof source === "string" ? "Opening document…" : "Importing…")
    try {
      const next = await openDocument(source)
      setDoc(next)
      setSession(value => value + 1)
      setMessage("")
    } catch (error) {
      setMessage(error.message)
    } finally {
      setBusy(false)
    }
  }

  useEffect(() => {
    const id = localStorage.getItem("readback")
    if (id) open(id)
  }, [])

  const importer = <Importer compact={!!doc} busy={busy} open={open} />
  return <div className={doc ? "app reading" : "app"}>
    <header className="mast">
      <div className="brand"><img src={mark} alt="" />Readback</div>
      {doc ? importer : <span className="local"><LockKeyhole /> Local reader</span>}
    </header>
    {doc ? <Reader key={session} doc={doc} busy={busy} message={message} notify={setMessage} /> :
      <main className="welcome">
        <section>
          <h1>What would you like to read?</h1>
          <p>Listen to a PDF or article and flag passages for your notes.</p>
          {importer}
          <div role="status">{busy && <LoaderCircle className="spin" />}{message}</div>
        </section>
      </main>}
  </div>
}

createRoot(document.getElementById("root")).render(<App />)
