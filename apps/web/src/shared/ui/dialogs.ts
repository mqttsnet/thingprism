import { shallowRef } from 'vue'

import { t } from '../i18n/text'

/**
 * Small questions asked from code: a line of text, one of a list, yes or no. Each returns a promise
 * of the answer, or null when it was closed. DialogHost shows them; one at a time.
 */
export interface Option<V = string> {
  value: V
  label: string
  hint?: string
  icon?: string
  country?: string
  chosen?: boolean
  /** A heading above the first of several that belong together. */
  group?: string
}

interface Base {
  title: string
  description?: string
}

export interface TextQuestion extends Base {
  kind: 'text'
  value: string
  placeholder?: string
  action: string
  /** Text over several lines. */
  long?: boolean
  type?: 'text' | 'date' | 'password'
  /** What is wrong with an answer, or null when it is fine. */
  check?: (value: string) => string | null
}

export interface ChoiceQuestion extends Base {
  kind: 'choice'
  options: readonly Option[]
}

export interface ConfirmQuestion extends Base {
  kind: 'confirm'
  action: string
  /** Instead of 「取消」, where the other answer is one as well. */
  cancel?: string
}

export type Question = TextQuestion | ChoiceQuestion | ConfirmQuestion

export interface Pending {
  id: number
  question: Question
  answer: (value: string | null) => void
}

export const pendingQuestion = shallowRef<Pending | null>(null)
let nextId = 0

function ask(question: Question): Promise<string | null> {
  pendingQuestion.value?.answer(null)
  return new Promise((resolve) => {
    const id = ++nextId
    pendingQuestion.value = {
      id,
      question,
      answer: (value) => {
        if (pendingQuestion.value?.id === id) pendingQuestion.value = null
        resolve(value)
      },
    }
  })
}

/** Ask for a line of text; answers it trimmed. */
export function askText(question: Omit<TextQuestion, 'kind' | 'action' | 'value'> & { value?: string; action?: string }) {
  return ask({ action: t('common.save'), value: '', ...question, kind: 'text' })
}

/** Ask to pick one of a list; answers its value. */
export function choose(question: Omit<ChoiceQuestion, 'kind'>): Promise<string | null> {
  return ask({ ...question, kind: 'choice' })
}

/** Ask before something that cannot be taken back. */
export async function confirm(question: Omit<ConfirmQuestion, 'kind'>): Promise<boolean> {
  return (await ask({ ...question, kind: 'confirm' })) !== null
}

/** Words separated by commas (either kind), without blanks and repeats: tags, projects. */
export function splitWords(text: string): string[] {
  return [...new Set(text.split(/[,，]/).map((word) => word.trim()).filter(Boolean))]
}
