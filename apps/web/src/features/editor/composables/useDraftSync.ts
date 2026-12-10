import { onBeforeUnmount, onMounted, ref, shallowRef } from 'vue'

import { ApiError } from '@/shared/api/client'
import { docText, figureAssetIds } from '@/shared/lib/doc'
import { idbDelete, idbGet, idbSet } from '@/shared/lib/idb'

import {
  createRevision,
  getDraft,
  sameContent,
  saveDraft,
  snapshotOf,
  type Draft,
  type RevisionReason,
  type Snapshot,
} from '../api'

export type SyncStatus = 'loading' | 'pending' | 'saving' | 'saved' | 'offline' | 'error' | 'conflict'
export type CommitResult = 'created' | 'unchanged' | 'failed'

/** Another window or member saved the draft first. ``mine`` is what this editor holds. */
export interface DraftConflict {
  mine: Snapshot
  theirs: Draft
}

interface PendingDraft {
  baseVersion: number
  snapshot: Snapshot
  at: string
}

export interface DraftSyncOptions {
  workspaceId: string
  documentId: string
  /** The editor's current content. */
  read: () => Snapshot
  /** Replace the editor's content, without counting it as an edit. */
  apply: (snapshot: Snapshot) => void
  /** True while an input method is composing; saving waits for it. */
  busy?: () => boolean
  /** Newer content from another window or member was loaded into the editor. */
  onRemote?: () => void
}

const AUTOSAVE_MS = 1200
const CHECKPOINT_MS = 10 * 60 * 1000
const MAX_RETRY_MS = 30_000
/** Browsers refuse keepalive requests over 64 KiB; larger drafts rely on the local copy. */
const KEEPALIVE_LIMIT = 60_000

function isBlank(s: Snapshot): boolean {
  return !s.title.trim() && !s.cover && !docText(s.body).trim() && !figureAssetIds(s.body).length
}

/**
 * Keeps the server draft in step with the editor (docs/architecture.md, 图文编辑).
 *
 * - Edits are saved about a second after typing stops, with the draft version as an optimistic
 *   lock. A stale version is a conflict; nothing is overwritten until the user chooses a side, and
 *   the side not chosen is kept as a revision so it can be recovered.
 * - While the server cannot be reached the latest content waits in IndexedDB and is retried; on
 *   the next visit it is picked up again (or compared, if the draft moved on meanwhile).
 * - Revisions are recorded on explicit save, on leaving, and every ten minutes of editing.
 * - When the window comes back into view with no local edits, newer remote content is loaded.
 */
export function useDraftSync(options: DraftSyncOptions) {
  const { workspaceId, documentId } = options
  const storageKey = `draft:${documentId}`

  const status = ref<SyncStatus>('loading')
  /** Local edits the server has not got yet. */
  const dirty = ref(false)
  /** Whether the server draft equals the latest revision. */
  const saved = ref(true)
  const version = ref(0)
  const headRevisionId = ref<string | null>(null)
  const savedAt = ref<string | null>(null)
  const errorMessage = ref('')
  const conflict = shallowRef<DraftConflict | null>(null)
  /** The last draft the server returned (with its checks, for platform versions). */
  const latest = shallowRef<Draft | null>(null)

  let edits = 0
  /** The document was deleted: nothing is saved or kept for it any more. */
  let discarded = false
  let timer: ReturnType<typeof setTimeout> | undefined
  let retryDelay = 0
  let inFlight: Promise<unknown> | null = null

  function accept(draft: Draft) {
    latest.value = draft
    version.value = draft.version
    saved.value = draft.saved
    headRevisionId.value = draft.head_revision_id
    savedAt.value = draft.updated_at
  }

  function settled(sentEdits: number) {
    retryDelay = 0
    errorMessage.value = ''
    if (edits === sentEdits) {
      dirty.value = false
      status.value = 'saved'
      void idbDelete(storageKey).catch(() => undefined)
    } else {
      schedule()
    }
  }

  function schedule(delay = AUTOSAVE_MS) {
    clearTimeout(timer)
    if (discarded) return
    timer = setTimeout(() => void flush(), delay)
  }

  function remember(snapshot: Snapshot) {
    const pending: PendingDraft = { baseVersion: version.value, snapshot, at: new Date().toISOString() }
    return idbSet(storageKey, JSON.parse(JSON.stringify(pending))).catch(() => undefined)
  }

  function fail(error: unknown) {
    if (discarded) return
    if (error instanceof ApiError && error.code === 'draft_conflict') {
      const theirs = error.details as Draft
      const mine = options.read()
      if (sameContent(mine, snapshotOf(theirs))) {
        // The same content was saved elsewhere (another window, or our own unload request).
        accept(theirs)
        settled(edits)
        return
      }
      clearTimeout(timer)
      conflict.value = { mine, theirs }
      status.value = 'conflict'
      return
    }
    const retryable = !(error instanceof ApiError) || error.status >= 500 || [408, 429].includes(error.status)
    if (!retryable) {
      // Retrying the same content will not help (invalid document, no permission, signed out).
      status.value = 'error'
      errorMessage.value = (error as ApiError).message
      return
    }
    status.value = 'offline'
    retryDelay = Math.min(retryDelay ? retryDelay * 2 : 2000, MAX_RETRY_MS)
    schedule(retryDelay)
  }

  /** Read the server draft; resume unsynced local edits from an earlier visit if there are any. */
  async function load(): Promise<Snapshot> {
    const draft = await getDraft(workspaceId, documentId)
    accept(draft)
    const remote = snapshotOf(draft)
    const pending = await idbGet<PendingDraft>(storageKey).catch(() => undefined)
    if (!pending || sameContent(pending.snapshot, remote)) {
      if (pending) void idbDelete(storageKey).catch(() => undefined)
      status.value = 'saved'
      return remote
    }
    edits += 1
    dirty.value = true
    if (pending.baseVersion === draft.version) {
      status.value = 'pending'
      schedule(0)
    } else {
      conflict.value = { mine: pending.snapshot, theirs: draft }
      status.value = 'conflict'
    }
    return pending.snapshot
  }

  /** Call on every edit. */
  function touch() {
    if (discarded) return
    edits += 1
    dirty.value = true
    if (conflict.value) return
    if (status.value !== 'offline') status.value = 'pending'
    schedule(status.value === 'offline' ? Math.max(retryDelay, AUTOSAVE_MS) : AUTOSAVE_MS)
  }

  /** Send unsaved edits now. Resolves once the server has them or the attempt failed. */
  async function flush(): Promise<void> {
    clearTimeout(timer)
    if (discarded) return
    if (inFlight) {
      await inFlight
      if (dirty.value && !conflict.value && status.value !== 'error') return flush()
      return
    }
    if (!dirty.value || conflict.value) return
    if (options.busy?.()) {
      schedule(300)
      return
    }
    const sentEdits = edits
    const snapshot = options.read()
    status.value = 'saving'
    const request = (async () => {
      await remember(snapshot)
      try {
        accept(await saveDraft(workspaceId, documentId, version.value, snapshot))
        settled(sentEdits)
      } catch (error) {
        fail(error)
      }
    })()
    inFlight = request.finally(() => (inFlight = null))
    await inFlight
  }

  /**
   * Save the content as a revision (and the draft with it). ``unchanged`` means the latest
   * revision already has this content.
   */
  async function commit(reason: Exclude<RevisionReason, 'conflict'>): Promise<CommitResult> {
    clearTimeout(timer)
    if (inFlight) await inFlight
    if (discarded) return 'unchanged'
    if (conflict.value) return 'failed'
    if (!dirty.value && saved.value) return 'unchanged'
    const sentEdits = edits
    const snapshot = options.read()
    // A new, still empty work gets no revision just for being opened and closed.
    if (reason !== 'save' && reason !== 'ai_before' && !headRevisionId.value && isBlank(snapshot)) {
      if (dirty.value) await flush()
      return 'unchanged'
    }
    status.value = 'saving'
    const request = (async (): Promise<CommitResult> => {
      await remember(snapshot)
      try {
        const result = await createRevision(workspaceId, documentId, snapshot, reason, version.value)
        if (result.draft) accept(result.draft)
        headRevisionId.value = result.revision.id
        saved.value = true
        settled(sentEdits)
        return result.created ? 'created' : 'unchanged'
      } catch (error) {
        fail(error)
        return 'failed'
      }
    })()
    inFlight = request.finally(() => (inFlight = null))
    return request
  }

  /**
   * Settle a conflict. The side not chosen is recorded as a revision (reason ``conflict``) first,
   * so it stays in the history.
   */
  async function resolve(choice: 'mine' | 'theirs'): Promise<void> {
    const current = conflict.value
    if (!current) return
    const mine = options.read()
    const theirs = snapshotOf(current.theirs)
    if (choice === 'mine') {
      await createRevision(workspaceId, documentId, theirs, 'conflict', null)
      conflict.value = null
      version.value = current.theirs.version
      edits += 1
      dirty.value = true
      status.value = 'pending'
      await flush()
    } else {
      await createRevision(workspaceId, documentId, mine, 'conflict', null)
      conflict.value = null
      accept(current.theirs)
      options.apply(theirs)
      settled(edits)
    }
  }

  /** Load newer remote content if there are no local edits. Returns whether anything changed. */
  async function refresh(): Promise<boolean> {
    if (discarded || dirty.value || inFlight || conflict.value || status.value === 'loading') return false
    try {
      const draft = await getDraft(workspaceId, documentId)
      if (dirty.value || inFlight || conflict.value) return false
      const changed = draft.version !== version.value
      accept(draft)
      if (changed) {
        options.apply(snapshotOf(draft))
        options.onRemote?.()
      }
      if (status.value === 'error' || status.value === 'offline') status.value = 'saved'
      return changed
    } catch {
      return false // the next save reports problems
    }
  }

  /** Called after the server changed the draft on our behalf (restoring a revision). */
  function replace(draft: Draft) {
    clearTimeout(timer)
    accept(draft)
    options.apply(snapshotOf(draft))
    settled(edits)
  }

  /**
   * The document was deleted: stop saving (a request already on its way is ignored when it
   * fails) and forget the copy kept in this browser.
   */
  function discard() {
    discarded = true
    clearTimeout(timer)
    dirty.value = false
    saved.value = true
    conflict.value = null
    errorMessage.value = ''
    status.value = 'saved'
    void idbDelete(storageKey).catch(() => undefined)
  }

  // Leaving the page: hand the latest content to the server in a request that outlives the page,
  // and keep a local copy in case that fails. Saving a revision here matches leaving in-app.
  function onPageHide() {
    if (discarded || status.value === 'loading' || (!dirty.value && saved.value)) return
    const snapshot = options.read()
    void remember(snapshot)
    if (conflict.value || (!headRevisionId.value && isBlank(snapshot))) return
    if (JSON.stringify(snapshot).length < KEEPALIVE_LIMIT) {
      void createRevision(workspaceId, documentId, snapshot, 'close', version.value, true).catch(() => undefined)
    }
  }

  function onBeforeUnload(event: BeforeUnloadEvent) {
    if (discarded) return
    const stuck = ['offline', 'error', 'conflict'].includes(status.value)
    const tooLarge = dirty.value && JSON.stringify(options.read()).length >= KEEPALIVE_LIMIT
    if (stuck || tooLarge) event.preventDefault()
  }

  function onVisible() {
    if (document.visibilityState === 'visible') void refresh()
  }

  function onOnline() {
    retryDelay = 0
    if (dirty.value) void flush()
  }

  const checkpoints = setInterval(() => {
    if (dirty.value || !saved.value) void commit('checkpoint')
  }, CHECKPOINT_MS)

  onMounted(() => {
    window.addEventListener('pagehide', onPageHide)
    window.addEventListener('beforeunload', onBeforeUnload)
    window.addEventListener('online', onOnline)
    window.addEventListener('focus', onVisible)
    document.addEventListener('visibilitychange', onVisible)
  })

  onBeforeUnmount(() => {
    clearTimeout(timer)
    clearInterval(checkpoints)
    window.removeEventListener('pagehide', onPageHide)
    window.removeEventListener('beforeunload', onBeforeUnload)
    window.removeEventListener('online', onOnline)
    window.removeEventListener('focus', onVisible)
    document.removeEventListener('visibilitychange', onVisible)
  })

  return {
    status,
    dirty,
    saved,
    version,
    headRevisionId,
    savedAt,
    errorMessage,
    conflict,
    latest,
    load,
    touch,
    flush,
    commit,
    resolve,
    refresh,
    replace,
    discard,
  }
}

export type DraftSync = ReturnType<typeof useDraftSync>
