/**
 * Every drawing the interface uses, as one SVG sprite: a file is named once here, everything else
 * writes its id (`<Icon name="openai" />`). One file per vendor, application or symbol in
 * src/assets/icons, so replacing a logo means replacing one file.
 */
const vendorFiles = import.meta.glob<string>('../../assets/icons/{providers,apps}/*.svg', {
  eager: true,
  query: '?raw',
  import: 'default',
})
const uiFiles = import.meta.glob<string>('../../assets/icons/ui/*.svg', { eager: true, query: '?raw', import: 'default' })

const nameOf = (path: string) => /([^/]+)\.svg$/.exec(path)![1]!

/** Logos of vendors and applications. They keep their own colours; monochrome ones take the text's. */
export const BRAND_ICONS: ReadonlySet<string> = new Set(Object.keys(vendorFiles).map(nameOf))
/** Our own line icons. */
export const UI_ICONS: ReadonlySet<string> = new Set(Object.keys(uiFiles).map(nameOf))

/** Shown for a vendor or application that brings no logo. */
export const FALLBACK_ICON = 'key'

/** Whether there is a drawing of that name. */
export const hasIcon = (name: string) => BRAND_ICONS.has(name) || UI_ICONS.has(name)

export function iconName(name: string | null | undefined): string {
  return name && hasIcon(name) ? name : FALLBACK_ICON
}

export const symbolId = (name: string) => `tp-icon-${name}`

/** One file as a `<symbol>`. Ids inside (gradients) get the file's name, so files cannot collide. */
export function toSymbol(name: string, svg: string): string {
  const open = /<svg\b[^>]*>/.exec(svg)![0]
  const viewBox = /viewBox="([^"]+)"/.exec(open)?.[1] ?? '0 0 24 24'
  const evenOdd = /fill-rule="evenodd"/.test(open) ? ' fill-rule="evenodd"' : ''
  let body = svg
    .slice(svg.indexOf(open) + open.length, svg.lastIndexOf('</svg>'))
    .replace(/<title>[\s\S]*?<\/title>/g, '')
  for (const [, id] of [...body.matchAll(/\bid="([^"]+)"/g)]) {
    const own = `${symbolId(name)}-${id!.replace(/[^\w-]/g, '')}`
    body = body
      .replaceAll(`id="${id}"`, `id="${own}"`)
      .replaceAll(`url(#${id})`, `url(#${own})`)
      .replaceAll(`href="#${id}"`, `href="#${own}"`)
  }
  return `<symbol id="${symbolId(name)}" viewBox="${viewBox}"><g${evenOdd}>${body}</g></symbol>`
}

/** Put the sprite into the page once; every `<use>` finds it there. */
export function mountSprite(target: Document = document): void {
  if (target.getElementById('tp-icons')) return
  const holder = target.createElement('div')
  holder.id = 'tp-icons'
  holder.setAttribute('aria-hidden', 'true')
  holder.style.cssText = 'position:absolute;width:0;height:0;overflow:hidden'
  const symbols = Object.entries({ ...vendorFiles, ...uiFiles }).map(([path, svg]) => toSymbol(nameOf(path), svg))
  holder.innerHTML = `<svg width="0" height="0"><defs>${symbols.join('')}</defs></svg>`
  target.body.prepend(holder)
}
