import { defineStore } from 'pinia'
import { shallowRef } from 'vue'

import type { Conversation, ConversationMove } from '@/features/instances/api'

/** The conversation somebody wants to go on with on another computer, and the one that is on its way there. */
export const useMoveConversation = defineStore('move-conversation', () => {
  const conversation = shallowRef<Conversation | null>(null)
  /** Begun on this page: how it ends is said here, wherever the person has gone meanwhile. */
  const followed = shallowRef<{ move: string; conversation: string } | null>(null)
  const open = (chosen: Conversation) => void (conversation.value = chosen)
  const close = () => void (conversation.value = null)
  return { conversation, followed, open, close }
})

/** A move as the list has it now: on the other computer it is still the same conversation. */
export function moveOf(conversations: readonly Conversation[] | undefined, id: string | undefined): ConversationMove | undefined {
  return conversations?.find((c) => c.move && c.move.id === id)?.move ?? undefined
}
