const ROOT_PX = 16

/**
 * Styles are written in px and shipped in rem, so the interface size (设置 → 外观) and the text size of
 * the browser scale text, spacing and layout together. Hairlines (1px and less) stay hairlines.
 */
export function pxToRem(value: string): string {
  return value.replace(/(?<![\w#.-])(-?\d*\.?\d+)px\b/g, (text, number: string) => {
    const px = Number(number)
    return Math.abs(px) <= 1 ? text : `${Math.round((px / ROOT_PX) * 10_000) / 10_000}rem`
  })
}

/** The same as a PostCSS plugin, for vite.config.ts. Media queries are left alone. */
export const remPlugin = () => ({
  postcssPlugin: 'px-to-rem',
  Declaration(declaration: { value: string }) {
    if (!declaration.value.includes('px') || declaration.value.includes('url(')) return
    const value = pxToRem(declaration.value)
    if (value !== declaration.value) declaration.value = value
  },
})
