import type { Component } from 'vue'

import type { BoardKind } from '../../content'
import Gate from './Gate.vue'
import Many from './Many.vue'
import Pool from './Pool.vue'
import Proxy from './Proxy.vue'
import Quota from './Quota.vue'
import Reset from './Reset.vue'
import Tokens from './Tokens.vue'
import Work from './Work.vue'

/** What is drawn on a card. Each gets the `item` it is about; what they share in looks is in ../board.css. */
export const FACES: Record<BoardKind, Component> = { quota: Quota, many: Many, tokens: Tokens, work: Work, reset: Reset, pool: Pool, proxy: Proxy, gate: Gate }
