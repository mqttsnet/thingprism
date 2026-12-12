import { useQuery } from '@tanstack/vue-query'
import { computed, toValue, type MaybeRefOrGetter } from 'vue'

import { api, unwrap, type Schemas } from '@/shared/api/client'

export type AIStatus = Schemas['AIStatus']
export type Provider = Schemas['ProviderOut']
export type ProviderCreate = Schemas['ProviderCreate']
export type ProviderUpdate = Schemas['ProviderUpdate']
export type ModelChoice = Schemas['ModelChoice']
export type ModelCatalog = Schemas['ModelCatalogOut']
export type ConversationSummary = Schemas['ConversationSummary']
export type Conversation = Schemas['ConversationOut']
export type Message = Schemas['MessageOut']
export type MessageCreate = Schemas['MessageCreate']
export type SendResult = Schemas['SendResult']
export type Suggestion = Schemas['SuggestionOut']
export type Task = Schemas['Task']
export type Selection = Schemas['Selection']
export type CitedSource = Schemas['CitedSource']

export const TASK_LABELS: Record<Task, string> = {
  chat: '提问',
  outline: '提纲',
  draft: '初稿',
  polish: '润色',
  shorten: '缩写',
  rewrite: '改写',
  adapt: '按平台改写',
}

const ws = (workspaceId: string) => ({ workspace_id: workspaceId })

/** Whether a model is ready. `enabled: false` (a workspace without the AI feature) skips the request. */
export function useAIStatus(workspaceId: MaybeRefOrGetter<string>, enabled: MaybeRefOrGetter<boolean> = true) {
  return useQuery({
    queryKey: computed(() => ['ai-status', toValue(workspaceId)]),
    enabled: computed(() => toValue(enabled)),
    queryFn: () =>
      unwrap(api.GET('/api/workspaces/{workspace_id}/ai/status', { params: { path: ws(toValue(workspaceId)) } })),
    staleTime: 30_000,
  })
}

// ---------------------------------------------------------------- providers

export function useProviders(workspaceId: MaybeRefOrGetter<string>, enabled: MaybeRefOrGetter<boolean> = true) {
  return useQuery({
    queryKey: computed(() => ['ai-providers', toValue(workspaceId)]),
    queryFn: () =>
      unwrap(api.GET('/api/workspaces/{workspace_id}/ai/providers', { params: { path: ws(toValue(workspaceId)) } })),
    enabled: computed(() => toValue(enabled)),
  })
}

export function createProvider(workspaceId: string, body: ProviderCreate): Promise<Provider> {
  return unwrap(api.POST('/api/workspaces/{workspace_id}/ai/providers', { params: { path: ws(workspaceId) }, body }))
}

export function updateProvider(workspaceId: string, providerId: string, body: ProviderUpdate): Promise<Provider> {
  return unwrap(
    api.PATCH('/api/workspaces/{workspace_id}/ai/providers/{provider_id}', {
      params: { path: { ...ws(workspaceId), provider_id: providerId } },
      body,
    }),
  )
}

export async function deleteProvider(workspaceId: string, providerId: string): Promise<void> {
  await unwrap(
    api.DELETE('/api/workspaces/{workspace_id}/ai/providers/{provider_id}', {
      params: { path: { ...ws(workspaceId), provider_id: providerId } },
    }),
  )
}

export function checkProvider(workspaceId: string, providerId: string): Promise<Provider> {
  return unwrap(
    api.POST('/api/workspaces/{workspace_id}/ai/providers/{provider_id}/check', {
      params: { path: { ...ws(workspaceId), provider_id: providerId } },
    }),
  )
}

/** Ask a model service which models it offers. Uses the saved key of `provider_id` when no key is typed. */
export async function listModels(workspaceId: string, body: Schemas['ModelListIn']): Promise<string[]> {
  const result = await unwrap(api.POST('/api/workspaces/{workspace_id}/ai/models', { params: { path: ws(workspaceId) }, body }))
  return result.models
}

/** The models a saved service listed when last asked (no request to the service). */
export function getProviderModels(workspaceId: string, providerId: string): Promise<ModelCatalog> {
  return unwrap(
    api.GET('/api/workspaces/{workspace_id}/ai/providers/{provider_id}/models', {
      params: { path: { ...ws(workspaceId), provider_id: providerId } },
    }),
  )
}

/** Ask a saved service again for its models with its saved key; a failure comes back in `error`. */
export function refreshProviderModels(workspaceId: string, providerId: string): Promise<ModelCatalog> {
  return unwrap(
    api.POST('/api/workspaces/{workspace_id}/ai/providers/{provider_id}/models/refresh', {
      params: { path: { ...ws(workspaceId), provider_id: providerId } },
    }),
  )
}

// ---------------------------------------------------------------- conversations

export function useConversations(workspaceId: MaybeRefOrGetter<string>, workId: MaybeRefOrGetter<string | null>) {
  return useQuery({
    queryKey: computed(() => ['ai-conversations', toValue(workspaceId), toValue(workId)]),
    queryFn: () =>
      unwrap(
        api.GET('/api/workspaces/{workspace_id}/ai/conversations', {
          params: { path: ws(toValue(workspaceId)), query: { work_id: toValue(workId) ?? undefined } },
        }),
      ),
  })
}

/** A conversation, polled while a reply is being generated. */
export function useConversation(workspaceId: MaybeRefOrGetter<string>, conversationId: MaybeRefOrGetter<string | null>) {
  return useQuery({
    queryKey: computed(() => ['ai-conversation', toValue(workspaceId), toValue(conversationId)]),
    queryFn: () =>
      unwrap(
        api.GET('/api/workspaces/{workspace_id}/ai/conversations/{conversation_id}', {
          params: { path: { ...ws(toValue(workspaceId)), conversation_id: toValue(conversationId)! } },
        }),
      ),
    enabled: computed(() => !!toValue(conversationId)),
    refetchInterval: (query) => (query.state.data?.running ? 400 : false),
  })
}

export function createConversation(workspaceId: string, workId: string | null): Promise<Conversation> {
  return unwrap(
    api.POST('/api/workspaces/{workspace_id}/ai/conversations', {
      params: { path: ws(workspaceId) },
      body: { work_id: workId, title: '' },
    }),
  )
}

export async function deleteConversation(workspaceId: string, conversationId: string): Promise<void> {
  await unwrap(
    api.DELETE('/api/workspaces/{workspace_id}/ai/conversations/{conversation_id}', {
      params: { path: { ...ws(workspaceId), conversation_id: conversationId } },
    }),
  )
}

export function sendMessage(workspaceId: string, conversationId: string, body: MessageCreate): Promise<SendResult> {
  return unwrap(
    api.POST('/api/workspaces/{workspace_id}/ai/conversations/{conversation_id}/messages', {
      params: { path: { ...ws(workspaceId), conversation_id: conversationId } },
      body,
    }),
  )
}

export function cancelMessage(workspaceId: string, messageId: string): Promise<Message> {
  return unwrap(
    api.POST('/api/workspaces/{workspace_id}/ai/messages/{message_id}/cancel', {
      params: { path: { ...ws(workspaceId), message_id: messageId } },
    }),
  )
}

export function retryMessage(
  workspaceId: string,
  messageId: string,
  requestId: string,
  model?: { provider_id: string; model: string } | null,
): Promise<SendResult> {
  return unwrap(
    api.POST('/api/workspaces/{workspace_id}/ai/messages/{message_id}/retry', {
      params: { path: { ...ws(workspaceId), message_id: messageId } },
      body: { request_id: requestId, ...(model ?? {}) },
    }),
  )
}

// ---------------------------------------------------------------- suggestions

export function acceptSuggestion(
  workspaceId: string,
  suggestionId: string,
  before: string,
  after: string,
): Promise<Suggestion> {
  return unwrap(
    api.POST('/api/workspaces/{workspace_id}/ai/suggestions/{suggestion_id}/accept', {
      params: { path: { ...ws(workspaceId), suggestion_id: suggestionId } },
      body: { before_revision_id: before, after_revision_id: after },
    }),
  )
}

export function discardSuggestion(workspaceId: string, suggestionId: string): Promise<Suggestion> {
  return unwrap(
    api.POST('/api/workspaces/{workspace_id}/ai/suggestions/{suggestion_id}/discard', {
      params: { path: { ...ws(workspaceId), suggestion_id: suggestionId } },
    }),
  )
}

export function revertSuggestion(workspaceId: string, suggestionId: string, draftVersion: number) {
  return unwrap(
    api.POST('/api/workspaces/{workspace_id}/ai/suggestions/{suggestion_id}/revert', {
      params: { path: { ...ws(workspaceId), suggestion_id: suggestionId } },
      body: { draft_version: draftVersion },
    }),
  )
}
