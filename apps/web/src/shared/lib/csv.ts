/**
 * Tables in and out: text copied from a spreadsheet or read from a CSV file, and CSV files that
 * spreadsheets open as expected (UTF-8 with a byte-order mark, so Excel shows Chinese correctly).
 */

/** The byte-order mark that tells Excel the file is UTF-8. */
export const BOM = String.fromCharCode(0xfeff)

/** A cell a spreadsheet would run as a formula starts with one of these. */
const FORMULA = /^[=+\-@\t\r]/

/** One CSV cell: quoted when needed, and kept as text when it would read as a formula. */
export function csvCell(value: string): string {
  const text = FORMULA.test(value) ? `'${value}` : value
  return /[",\r\n]/.test(text) ? `"${text.replace(/"/g, '""')}"` : text
}

export function toCsv(rows: readonly (readonly string[])[]): string {
  return `${BOM}${rows.map((row) => row.map(csvCell).join(',')).join('\r\n')}\r\n`
}

/** Undo what ``csvCell`` did to keep a formula-like cell as text. */
export function unguard(cell: string): string {
  return /^'[=+\-@]/.test(cell) ? cell.slice(1) : cell
}

/**
 * Rows of trimmed cells. Cells are separated by tabs (copied from a spreadsheet) when there are
 * any, else by commas (a CSV file; full-width commas when there are no others), else by runs of
 * spaces. Quoted cells may hold the separator, doubled quotes and line breaks. Empty rows are left out.
 */
export function parseTable(text: string): string[][] {
  return parseRows(text).map((r) => r.cells)
}

/** ``parseTable`` with each row's number, counting the empty rows left out, as a spreadsheet numbers them. */
export function parseRows(text: string): { row: number; cells: string[] }[] {
  const body = text.startsWith(BOM) ? text.slice(1) : text
  const separator = body.includes('\t') ? '\t' : body.includes(',') ? ',' : body.includes('，') ? '，' : null
  const rows = separator ? split(body, separator) : body.split(/\r?\n/).map((line) => line.trim().split(/\s+/))
  return rows.map((row, index) => ({ row: index + 1, cells: row.map((cell) => cell.trim()) })).filter((r) => r.cells.some(Boolean))
}

function split(body: string, separator: string): string[][] {
  const rows: string[][] = []
  let row: string[] = []
  let cell = ''
  let quoted = false
  for (let i = 0; i < body.length; i++) {
    const c = body[i]!
    if (quoted) {
      if (c !== '"') cell += c
      else if (body[i + 1] === '"') {
        cell += '"'
        i++
      } else quoted = false
    } else if (c === '"' && !cell.trim()) {
      quoted = true
      cell = ''
    } else if (c === separator) {
      row.push(cell)
      cell = ''
    } else if (c === '\n' || c === '\r') {
      row.push(cell)
      rows.push(row)
      row = []
      cell = ''
      if (c === '\r' && body[i + 1] === '\n') i++
    } else cell += c
  }
  if (cell || row.length) {
    row.push(cell)
    rows.push(row)
  }
  return rows
}

/** A text file's contents: UTF-8, or GB18030 as Excel saves CSV on Chinese Windows. */
export async function readText(file: Blob): Promise<string> {
  const bytes = await file.arrayBuffer()
  try {
    return new TextDecoder('utf-8', { fatal: true }).decode(bytes)
  } catch {
    return new TextDecoder('gb18030').decode(bytes)
  }
}
