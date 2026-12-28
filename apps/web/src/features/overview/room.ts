/** How many rows there is room for, and how high each of them is. In px. */
export interface Fit {
  rows: number
  height: number
}

/** A row as low as it may be, with air, and the line that counts the rest. */
/** `fewest`: as many always stand there; the page scrolls when even they do not fit. */
export const ACCOUNT_ROW = { least: 42, most: 72, fewest: 5 } as const
export const SOURCE_ROW = { least: 48, most: 80, fewest: 4 } as const
export const MORE_LINE = 26

/** All rows when they fit, with more air when there is room; else as many as do, and the line about the rest. */
export function fit(total: number, room: number, { least, most, fewest }: { least: number; most: number; fewest: number }): Fit {
  const all = total * least <= room
  const rows = all ? total : Math.min(total, Math.max(fewest, Math.floor((room - MORE_LINE) / least)))
  const height = Math.min(most, Math.max(least, (all ? room : room - MORE_LINE) / Math.max(1, rows)))
  return { rows, height: Math.floor(height) }
}

/** The height the picture is glad of: more would only be air. */
export const wished = (accounts: number, sources: number): number =>
  Math.max(accounts * ACCOUNT_ROW.most, sources * SOURCE_ROW.most, ACCOUNT_ROW.fewest * ACCOUNT_ROW.most)
