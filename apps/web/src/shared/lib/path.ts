const HOME = /^(?:\/(?:Users|home)\/[^/]+|[A-Za-z]:\\Users\\[^\\]+)(?=[/\\]|$)/

/** A folder as people know it: their own home is `~`, also on another computer than this one. */
export const homePath = (path: string): string => path.replace(HOME, '~')

const ROOM = 26

/** The same where there is little room: the end says which folder it is. */
export function shortPath(path: string): string {
  const shown = homePath(path)
  if (shown.length <= ROOM) return shown
  const mark = shown.includes('\\') ? '\\' : '/'
  const parts = shown.split(mark)
  return parts.length > 3 ? ['…', ...parts.slice(-2)].join(mark) : shown
}
