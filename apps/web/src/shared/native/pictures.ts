import { symbolId } from '../icons/sprite'

/** The small picture of a system notification, drawn here because only the page has the logos. */
export type NoticePicture = { left: number; color: string } | { logo: string; dot?: string }

export interface PictureColors {
  plate: string
  ink: string
  track: string
}

const SIZE = 128

/**
 * What is left as a ring with its number, or a vendor's logo, on a plate of its own: the notification may be
 * light or dark, and nobody tells us which. Undefined where it cannot be drawn; the notification goes without.
 */
export async function drawPicture(what: NoticePicture, { plate, ink, track }: PictureColors): Promise<Blob | undefined> {
  try {
    const canvas = document.createElement('canvas')
    canvas.width = canvas.height = SIZE
    const draw = canvas.getContext('2d')!
    draw.fillStyle = plate
    draw.beginPath()
    draw.roundRect(0, 0, SIZE, SIZE, 28)
    draw.fill()
    if ('left' in what) ring(draw, what.left, what.color, ink, track)
    else {
      draw.drawImage(await logo(what.logo, ink), 26, 26, 76, 76)
      if (what.dot) circle(draw, what.dot, plate)
    }
    return await new Promise((resolve) => canvas.toBlob((blob) => resolve(blob ?? undefined), 'image/png'))
  } catch {
    return undefined
  }
}

function ring(draw: CanvasRenderingContext2D, left: number, color: string, ink: string, track: string) {
  const [middle, radius, top] = [SIZE / 2, 46, -Math.PI / 2]
  const arc = (style: string, part: number) => {
    draw.strokeStyle = style
    draw.beginPath()
    draw.arc(middle, middle, radius, top, top + part * 2 * Math.PI)
    draw.stroke()
  }
  draw.lineWidth = 11
  draw.lineCap = 'round'
  arc(track, 1)
  if (left > 0) arc(color, Math.min(left, 100) / 100)
  draw.fillStyle = ink
  draw.font = '600 38px ui-rounded, "SF Pro Rounded", -apple-system, "Segoe UI", system-ui, sans-serif'
  draw.textAlign = 'center'
  draw.textBaseline = 'middle'
  draw.fillText(String(left), middle, middle + 2)
}

/** The colour of the account, at the corner of its logo. */
function circle(draw: CanvasRenderingContext2D, color: string, edge: string) {
  for (const [style, radius] of [[edge, 19], [color, 14]] as const) {
    draw.fillStyle = style
    draw.beginPath()
    draw.arc(100, 100, radius, 0, 2 * Math.PI)
    draw.fill()
  }
}

/** A drawing of the sprite as an image of its own. */
async function logo(name: string, ink: string): Promise<HTMLImageElement> {
  const symbol = document.getElementById(symbolId(name))
  if (!symbol) throw new Error(`no drawing of ${name}`)
  const svg = document.createElementNS('http://www.w3.org/2000/svg', 'svg')
  svg.setAttribute('viewBox', symbol.getAttribute('viewBox') ?? '0 0 24 24')
  svg.setAttribute('width', String(SIZE))
  svg.setAttribute('height', String(SIZE))
  svg.setAttribute('fill', 'currentColor')
  svg.setAttribute('color', ink)
  svg.innerHTML = symbol.innerHTML
  const image = new Image()
  image.src = `data:image/svg+xml;charset=utf-8,${encodeURIComponent(new XMLSerializer().serializeToString(svg))}`
  await image.decode()
  return image
}
