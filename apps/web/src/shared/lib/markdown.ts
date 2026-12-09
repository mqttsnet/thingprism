/**
 * Light Markdown for assistant replies, as HTML. The text is escaped first, so the result only
 * contains the tags made here: paragraphs, headings, lists, quotes, bold, italic, code and
 * http(s) links (opened in a new tab).
 */
const ESCAPES: Record<string, string> = { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }

export function escapeHtml(text: string): string {
  return text.replace(/[&<>"']/g, (c) => ESCAPES[c]!)
}

function inline(text: string): string {
  return escapeHtml(text)
    .replace(/`([^`]+)`/g, '<code>$1</code>')
    .replace(/\*\*(.+?)\*\*/g, '<strong>$1</strong>')
    .replace(/(^|[^*\w])\*([^*\s](?:[^*]*[^*\s])?)\*(?!\*)/g, '$1<em>$2</em>')
    .replace(
      /\[([^\]]+)\]\((https?:\/\/[^)\s]+)\)/g,
      (_m, label: string, href: string) => `<a href="${href}" target="_blank" rel="noopener noreferrer">${label}</a>`,
    )
    .replace(
      /\[([^\]]+)\]\((\/w\/[^)\s]+)\)/g,
      (_m, label: string, href: string) => `<a href="${href}" data-app-link>${label}</a>`,
    )
    .replace(/\[(\d{1,2})\]/g, '<sup class="cite">[$1]</sup>')
}

export function renderLight(text: string): string {
  const out: string[] = []
  let list: 'ul' | 'ol' | null = null
  let quote = false
  const close = () => {
    if (list) out.push(`</${list}>`)
    if (quote) out.push('</blockquote>')
    list = null
    quote = false
  }
  for (const raw of text.replace(/\r\n?/g, '\n').split('\n')) {
    const line = raw.trimEnd()
    if (!line.trim()) {
      close()
      continue
    }
    const heading = /^(#{1,6})\s+(.*)$/.exec(line)
    const bullet = /^\s*[-*+•]\s+(.*)$/.exec(line)
    const ordered = /^\s*\d{1,4}[.、)）]\s*(.+)$/.exec(line)
    const quoted = /^\s*>\s?(.*)$/.exec(line)
    if (heading) {
      close()
      out.push(`<h4>${inline(heading[2]!)}</h4>`)
    } else if (bullet || ordered) {
      const kind = bullet ? 'ul' : 'ol'
      if (quote || list !== kind) close()
      if (!list) out.push(`<${kind}>`)
      list = kind
      out.push(`<li>${inline((bullet ?? ordered)![1]!)}</li>`)
    } else if (quoted) {
      if (list) close()
      if (!quote) out.push('<blockquote>')
      quote = true
      out.push(`<p>${inline(quoted[1]!)}</p>`)
    } else {
      close()
      out.push(`<p>${inline(line.trim())}</p>`)
    }
  }
  close()
  return out.join('')
}
