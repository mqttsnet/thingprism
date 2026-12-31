import { useLook } from '@/app/look'
import { PAPER } from '@/app/theme'
import { drawPicture } from '@/shared/native/pictures'
import { tintOfLeft, type NoticeFace } from '@/shared/ui/notices'

const COLORS = { plate: PAPER.light, ink: PAPER.ink, track: PAPER.track }

/** The picture of a notification of the system: what is left, else the logo. A sign alone says no more than the words. */
export function usePictures() {
  const look = useLook()
  return async (face: NoticeFace): Promise<Blob | undefined> => {
    const { tintGood, tintWait, tintBad, tintInfo } = look.palette
    const color = { good: tintGood, wait: tintWait, bad: tintBad, info: tintInfo }
    if (typeof face.left === 'number') return drawPicture({ left: face.left, color: color[tintOfLeft(face.left)] }, COLORS)
    return face.icon && !face.tint ? drawPicture({ logo: face.icon, dot: face.dot }, COLORS) : undefined
  }
}
