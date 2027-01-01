import type { Middleware } from 'openapi-fetch'

/** Where the live channel was before the server read what it answers (see core/live.py). */
export const POSITION_HEADER = 'X-ThingPrism-Live'

/** What a page shows was read within this time before it connects. */
const LATELY_MS = 10_000

let known: { at: number; position: string }[] = []
/** Nothing is from the future, except when the clock was set back. */
const lately = () => (known = known.filter(({ at }) => at <= Date.now() && Date.now() - at < LATELY_MS))

export const positionMiddleware: Middleware = {
  onResponse({ response }) {
    const position = response.headers.get(POSITION_HEADER)
    if (position) known = [...lately(), { at: Date.now(), position }]
  },
}

/** From here on the page has to hear everything: the earliest, as an answer that took longer may be from then. */
export const livePosition = (): string | undefined => lately()[0]?.position
