import { json } from "./api"

export class Player {
  constructor(doc, render, notify) {
    this.doc = doc
    this.render = render
    this.notify = notify
    this.audio = new Audio()
    this.seq = doc.resume_seq
    this.epoch = doc.epoch
    this.playing = false
    this.started = false
    this.pending = Promise.resolve()
  }

  update() {
    this.render({ seq: this.seq, playing: this.playing, started: this.started })
  }

  post(route, data) {
    const result = this.pending.then(() => json(this.doc.path + route, data))
    this.pending = result.catch(error => this.notify(error.message))
    return result
  }

  release() {
    this.audio.onended = null
    this.audio.pause()
    if (this.clip) URL.revokeObjectURL(this.clip)
    this.clip = null
  }

  stop() {
    this.load?.abort()
    this.playing = false
    this.release()
  }

  seek(seq, play = this.playing) {
    this.stop()
    this.finished = false
    this.seq = seq
    this.notify("")
    this.seeking = this.post("/seek", { seq })
    this.playing = play
    if (play) this.listen()
    else this.update()
  }

  pause() {
    this.playing = false
    this.audio.pause()
    this.load?.abort()
    this.post("/position", { seq: this.seq })
    this.update()
  }

  toggle() {
    this.notify("")
    if (this.playing) this.pause()
    else if (this.finished) this.seek(this.doc.default_start_seq, true)
    else this.listen()
  }

  async listen() {
    this.load = new AbortController()
    const { signal } = this.load
    this.playing = true
    if (this.started) this.update()
    else this.render(previous => ({ ...previous, playing: true }))
    try {
      if (this.seeking) {
        const { epoch } = await this.seeking
        if (signal.aborted) return
        this.epoch = epoch
        this.seeking = null
      }
      while (!signal.aborted && this.seq < this.doc.count) {
        const seq = this.seq
        if (!this.clip) {
          const response = await fetch(this.doc.path + "/sentences/" + seq + "/audio", { signal })
          if (signal.aborted) return
          if (response.status === 204 || response.status === 503) {
            if (response.status === 503) this.notify("Voice unavailable. Skipped a sentence.")
            this.seq++
            continue
          }
          if (!response.ok) throw new Error("Could not load audio.")
          const blob = await response.blob()
          if (signal.aborted) return
          this.clip = URL.createObjectURL(blob)
          this.audio.src = this.clip
        }
        this.audio.onended = async () => {
          if (signal.aborted) return
          this.release()
          try {
            await this.post("/played", { seq, epoch: this.epoch })
            if (signal.aborted || !this.playing) return
            this.seq++
            this.listen()
          } catch {
            if (!signal.aborted) this.pause()
          }
        }
        await this.audio.play()
        if (signal.aborted) return
        this.started = true
        this.update()
        return
      }
      if (signal.aborted) return
      this.seq = this.doc.count - 1
      this.finished = true
      this.playing = false
      this.update()
      this.notify("End of document")
    } catch (error) {
      if (signal.aborted || !this.playing) return
      this.stop()
      this.update()
      this.notify(error.message)
    }
  }
}
