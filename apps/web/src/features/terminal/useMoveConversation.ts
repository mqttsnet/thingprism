import { defineStore } from 'pinia'
import { shallowRef } from 'vue'

import type { Conversation } from '@/features/instances/api'

/** The conversation somebody wants to go on with on another computer. */
export const useMoveConversation = defineStore('move-conversation', () => {
  const conversation = shallowRef<Conversation | null>(null)
  const open = (chosen: Conversation) => void (conversation.value = chosen)
  const close = () => void (conversation.value = null)
  return { conversation, open, close }
})
