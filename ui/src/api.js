const messages = {
  NOT_FOUND: "This document is no longer available.",
  BLOCKED_ADDRESS: "Choose a publicly accessible article URL.",
  FETCH_FAILED: "Could not fetch the article. Check the URL and try again.",
  NO_ARTICLE: "No readable article was found at this URL.",
  TOO_LARGE: "The article is larger than 5 MB.",
  NO_TEXT: "This PDF has too little readable text. Scans are not supported.",
  ENCRYPTED: "Open an unlocked copy of this PDF.",
  CORRUPT: "Could not read this PDF.",
  UNSUPPORTED: "Choose a PDF file.",
  TOO_LONG: "Select up to 20 sentences at a time.",
  EMPTY: "Flag a passage or listen to a page before exporting.",
  RENDERER_MISSING: "PDF export requires Chromium. Try Markdown instead."
}

export async function request(path, data) {
  const pdf = data instanceof File
  const response = await fetch(path, data === undefined ? {} : {
    method: "POST",
    headers: { "Content-Type": pdf ? "application/pdf" : "application/json" },
    body: pdf ? data : JSON.stringify(data)
  })
  if (!response.ok) {
    const { code } = await response.json()
    throw new Error(messages[code] || code || response.statusText)
  }
  return response
}

export async function json(path, data) {
  const response = await request(path, data)
  return response.status === 204 ? null : response.json()
}

export async function openDocument(source) {
  const id = typeof source === "string" ? source : (await json("/documents", source)).document_id
  const path = "/documents/" + encodeURIComponent(id)
  const doc = await json(path)
  const pages = []
  for (let i = 0; i < doc.pages.length; i += 6) {
    const batch = doc.pages.slice(i, i + 6).filter(page => page.sentence_count)
    pages.push(...await Promise.all(batch.map(page => json(path + "/pages/" + page.number))))
  }
  const { epoch } = await json(path + "/seek", { seq: doc.resume_seq })
  localStorage.setItem("readback", id)
  return { ...doc, path, epoch, pages, count: pages.at(-1).sentences.at(-1).seq + 1 }
}

export async function download(path, format) {
  const response = await request(path + "/export", { format })
  const link = document.createElement("a")
  link.href = URL.createObjectURL(await response.blob())
  link.download = "readback." + format
  link.click()
  setTimeout(() => URL.revokeObjectURL(link.href), 30000)
}
