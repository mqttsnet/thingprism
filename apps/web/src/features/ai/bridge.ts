import type { Ref } from 'vue'

import type { Draft } from '@/features/editor/api'

import type { Selection, Suggestion } from './api'

/** Where the text a suggestion would replace is now, and what it says. */
export interface Located {
  from: number
  to: number
  text: string
}

/**
 * What the assistant panel needs from the open editor. The editor applies suggestions itself and
 * saves them through the same draft and revision endpoints as manual edits.
 */
export interface AssistantBridge {
  documentId: string
  /** The current text selection; null when nothing (or only an image) is selected. */
  selection: Readonly<Ref<Selection | null>>
  /** Save pending edits. The draft version a request is based on, or null when saving failed. */
  prepare(): Promise<number | null>
  /** Follow a selection through later edits; ``key`` is the question (user message) it was sent with. */
  track(key: string, selection: Selection): void
  /** The text a replace suggestion would change, as it is now; null when it cannot be found. */
  locate(suggestion: Suggestion, key: string): Located | null
  /**
   * Apply a suggestion: record a revision before, change the document, record a revision after.
   * Returns both revision IDs, or a message saying why it could not be done.
   */
  apply(suggestion: Suggestion, at: Located | null): Promise<{ before: string; after: string } | string>
  /** Load a draft the server restored (undoing an accepted suggestion). */
  replace(draft: Draft): void
  draftVersion(): number
  /** Set for platform versions: the platform's name. The assistant then offers 「按平台改写」. */
  platformName?: () => string | null
}
