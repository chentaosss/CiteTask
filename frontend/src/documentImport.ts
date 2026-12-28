// 文件只在浏览器中读取。用空行标记段落，保存后由 Flask 统一编号。
export const fileTypes = '.docx,.md,.markdown,.pdf,.txt'
const numbered = /^(?:[一二三四五六七八九十百]+、|[（(][一二三四五六七八九十百\d]+[）)]|\d+(?:、|[.．](?!\d)))/
const bullet = /^(?:[-+*•]|\d+\))\s+/
const maxText = 200_000

// 对应后端 split_paragraphs 的空行和行首编号，实际段号以保存结果为准。
export function estimateChunks(body: string) {
  let count = 0
  let start = true
  for (const line of body.split('\n')) {
    const value = line.trim()
    if (value && (start || numbered.test(value))) count++
    start = !value
  }
  return count
}

function checkSize(size: number) {
  if (size > maxText) throw Error('提取的正文超过 20 万字符，请按章节分成多个文件导入。')
}

function textFile(bytes: Uint8Array) {
  const encoding = bytes[0] === 255 && bytes[1] === 254 ? 'utf-16le'
    : bytes[0] === 254 && bytes[1] === 255 ? 'utf-16be' : 'utf-8'
  for (const name of [encoding, 'gb18030']) {
    try { return new TextDecoder(name, { fatal: true }).decode(bytes) }
    catch { /* 尝试下一种编码 */ }
  }
  throw Error('无法识别文字编码，请另存为 UTF-8 后再导入。')
}

// 按字符而非 UTF-16 码元切分，避免拆开表情或生僻字。
function splitLong(block: string) {
  const chars = Array.from(block)
  const parts = []
  let start = 0
  while (chars.length - start > 480) {
    let end = start + 480
    for (const boundary of [/[。！？；!?\n]/, /[，、,.\s]/]) {
      let cut = end
      while (cut > start + 240 && !boundary.test(chars[cut - 1]!)) cut--
      if (cut > start + 240) {
        end = cut
        break
      }
    }
    parts.push(chars.slice(start, end).join('').trim())
    start = end
  }
  parts.push(chars.slice(start).join('').trim())
  return parts.filter(Boolean)
}

export function prepareBody(text: string, markdown: boolean) {
  checkSize(text.length)
  if (/[\u0000-\u0008\u000e-\u001f\ufffd]/.test(text)) {
    throw Error('文件含有无法识别的字符，请检查文件格式或文字编码。')
  }
  const blocks: string[] = []
  let lines: string[] = []
  function flush() {
    const block = lines.join('\n').trim()
    if (block) blocks.push(...splitLong(block))
    lines = []
  }
  let fence = ''
  for (const line of text.replace(/\r\n?/g, '\n').split('\n')) {
    const value = line.trim()
    const marker = markdown && value.match(/^(\x60{3,}|~{3,})/)?.[0]
    if (fence) {
      lines.push(line)
      if (marker && marker.startsWith(fence)) {
        fence = ''
        flush()
      }
      continue
    }
    if (!value || marker || numbered.test(value) || bullet.test(value) ||
        (markdown && /^#{1,6}(?:\s|$)/.test(value))) flush()
    if (marker) fence = marker
    if (value) lines.push(line)
  }
  flush()
  if (!blocks.length) throw Error('文件中没有可导入的正文。')
  const body = blocks.join('\n\n')
  if (estimateChunks(body) > 3000) throw Error('资料超过 3000 段，请按章节拆分后导入。')
  return body
}

async function wordText(bytes: Uint8Array) {
  const { unzipSync } = await import('fflate')
  const key = 'word/document.xml'
  const invalid = '无法读取 Word 正文，请检查文件是否损坏、加密或并非 DOCX 格式。'
  let xml: Uint8Array | undefined
  let size = 0
  try {
    xml = unzipSync(bytes, {
      filter(entry) {
        if (entry.name !== key) return false
        size += entry.originalSize
        return size <= 16 * 1024 * 1024
      },
    })[key]
  } catch {
    throw Error(invalid)
  }
  if (size > 16 * 1024 * 1024) throw Error('Word 内部正文过大，请分章节导入。')
  if (!xml || xml.length !== size) throw Error(invalid)
  const source = textFile(xml)
  if (/<!DOCTYPE/i.test(source)) throw Error(invalid)
  const root = new DOMParser().parseFromString(source, 'application/xml').documentElement
  if (root.localName !== 'document' || !root.namespaceURI) throw Error(invalid)
  const ns = root.namespaceURI
  const body = root.getElementsByTagNameNS(ns, 'body')[0]
  if (!body) throw Error(invalid)
  // 同一段可能被拆成多个字体片段。表格按行读取，保留单元格关系。
  const blocks: string[] = []
  function paragraph(p: Element) {
    let value = ''
    for (const tag of p.getElementsByTagNameNS(ns, '*')) {
      if (tag.localName === 't') value += tag.textContent
      if (tag.localName === 'tab') value += '\t'
      if (tag.localName === 'br' || tag.localName === 'cr') value += '\n'
    }
    return value.trim()
  }
  for (const el of body.getElementsByTagNameNS(ns, '*')) {
    if (el.localName === 'p' && !el.closest('*|tbl') && !el.parentElement?.closest('*|p')) {
      blocks.push(paragraph(el))
    } else if (el.localName === 'tr' && !el.parentElement?.closest('*|tr')) {
      const cells = Array.from(el.children).filter(cell => cell.localName === 'tc')
      const values = cells.map(cell => Array.from(cell.getElementsByTagNameNS(ns, 'p'), paragraph).join(' ').trim())
      if (values.some(Boolean)) blocks.push(values.join(' | '))
    }
  }
  return blocks.filter(Boolean).join('\n\n')
}

async function pdfText(bytes: Uint8Array<ArrayBuffer>, signal: AbortSignal) {
  const [pdf, worker] = await Promise.all([import('pdfjs-dist'), import('pdfjs-dist/build/pdf.worker.min.mjs?worker&url')])
  signal.throwIfAborted()
  pdf.GlobalWorkerOptions.workerSrc = worker.default
  const base = import.meta.env.DEV ? '/node_modules/pdfjs-dist/' : '/assets/pdfjs/'
  const task = pdf.getDocument({
    data: bytes, cMapUrl: base + 'cmaps/', standardFontDataUrl: base + 'standard_fonts/',
    useWasm: false, useWorkerFetch: true, stopAtErrors: true,
  })
  const stop = () => { void task.destroy() }
  signal.addEventListener('abort', stop, { once: true })
  try {
    const document = await task.promise
    if (document.numPages > 200) throw Error('PDF 超过 200 页，请拆分后导入。')
    const pages = []
    let size = 0
    for (let number = 1; number <= document.numPages; number++) {
      signal.throwIfAborted()
      const page = await document.getPage(number)
      const { items } = await page.getTextContent()
      let text = ''
      let previousY = 0
      let previousSize = 0
      let newline = false
      for (const part of items) {
        if (!('str' in part)) continue
        const y = part.transform[5]
        const gap = Math.abs(y - previousY)
        const height = Math.max(previousSize, part.height, 1)
        if (part.str.trim() && text && (newline || gap > height * .65)) {
          // 合并排版造成的软换行，段间距、字号、条目或句末提示新段落。
          if (gap > height * 1.8 || Math.abs(part.height - previousSize) > height * .2 ||
              numbered.test(part.str.trim()) || bullet.test(part.str.trim()) || /[。！？；]\s*$/.test(text)) {
            text += '\n\n'
          } else if (/[a-z0-9,.]$/i.test(text) && /^[a-z0-9]/i.test(part.str)) {
            text += ' '
          }
        }
        text += part.str
        size += part.str.length
        checkSize(size)
        if (part.str.trim()) {
          previousY = y
          previousSize = part.height
          newline = false
        }
        if (part.hasEOL) newline = true
      }
      page.cleanup()
      if (text.trim()) pages.push(text.trim())
    }
    if (!pages.length) throw Error('PDF 未提取到文字。扫描件请先进行 OCR 文字识别。')
    const skipped = document.numPages - pages.length
    return { text: pages.join('\n\n'), warning: skipped ? '有 ' + skipped + ' 页未提取到文字，请核对扫描页或空白页。' : '' }
  } catch (error) {
    if (error instanceof Error && error.name === 'PasswordException') throw Error('PDF 受密码保护，请解密后再导入。')
    if (error instanceof Error && /^(PDF |提取的正文)/.test(error.message)) throw error
    throw Error('PDF 解析失败，请确认文件完整且可正常打开。')
  } finally {
    signal.removeEventListener('abort', stop)
    if (!signal.aborted) await task.destroy()
  }
}

export async function readDocument(file: File, signal: AbortSignal) {
  const ext = file.name.match(/\.[^.]+$/)?.[0].toLowerCase() ?? ''
  if (ext === '.doc') throw Error('旧版 Word 文档请先另存为 .docx 再导入。')
  if (!fileTypes.split(',').includes(ext)) throw Error('请选择 DOCX、Markdown、PDF 或 TXT 文件。')
  if (!file.size) throw Error('文件为空，请重新选择。')
  if (file.size > 10 * 1024 * 1024) throw Error('文件超过 10 MB，请拆分后再导入。')
  const bytes = new Uint8Array(await file.arrayBuffer())
  signal.throwIfAborted()
  if (ext === '.pdf' && !new TextDecoder().decode(bytes.subarray(0, 1024)).includes('%PDF-')) {
    throw Error('文件不是有效的 PDF，请检查文件格式。')
  }
  const { text, warning } = ext === '.pdf' ? await pdfText(bytes, signal)
    : { text: ext === '.docx' ? await wordText(bytes) : textFile(bytes), warning: '' }
  const title = Array.from(file.name.slice(0, -ext.length).trim()).slice(0, 200).join('')
  return { title, body: prepareBody(text, ext === '.md' || ext === '.markdown'), warning }
}
