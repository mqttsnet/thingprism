/** A length for an inline style, in the unit the stylesheets use (they are written in px, shipped in rem). */
export const rem = (px: number): string => `${px / 16}rem`
