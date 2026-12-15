<script setup lang="ts">
import {
  alertController,
  IonButton,
  IonFooter,
  IonNote,
  IonSpinner,
  IonTextarea,
  IonToolbar,
  onIonViewWillLeave,
  useIonRouter,
} from '@ionic/vue'
import { IconBold, IconH2, IconItalic, IconList, IconPhoto, IconQuote } from '@tabler/icons-vue'
import { useQueryClient } from '@tanstack/vue-query'
import { Placeholder } from '@tiptap/extensions'
import StarterKit from '@tiptap/starter-kit'
import { Editor, EditorContent } from '@tiptap/vue-3'
import { computed, onBeforeUnmount, onMounted, ref, shallowRef } from 'vue'
import { useI18n } from 'vue-i18n'
import { useRoute } from 'vue-router'

import { createRevision, getDraft, saveDraft, type Draft, type Fields, type Snapshot } from '@/features/editor/api'
import { assetUrl, uploadAsset } from '@/features/media/api'
import { ApiError } from '@/shared/api/client'
import type { DocNode } from '@/shared/lib/doc'

import { failed } from '../lib/feedback'
import { getWork } from '../lib/works'
import { PhoneFigure } from '../ui/figure'
import Page from '../ui/Page.vue'
import { useCurrentWorkspace } from '../workspace'

/**
 * Write on the phone: the title and the text of a work (or of one of its platform versions,
 * `?doc=`), with photos from the camera or the album. Saved as you type, like the web editor; a
 * revision is recorded when you leave. Platform fields, the cover and AI suggestions stay on the
 * computer.
 */
const { t } = useI18n()
const route = useRoute()
const ionRouter = useIonRouter()
const current = useCurrentWorkspace()
const client = useQueryClient()
const workId = computed(() => String(route.params.workId))

const documentId = ref('')
const title = ref('')
const editor = shallowRef<Editor | null>(null)
const status = ref<'loading' | 'saved' | 'pending' | 'saving' | 'error'>('loading')
const uploading = ref(0)
const picker = ref<HTMLInputElement | null>(null)
let version = 0
let cover: string | null = null
let fields: Fields = {}
let changed = false
let timer: number | undefined

const backTo = computed(() => `/works/${workId.value}`)

function snapshot(): Snapshot {
  return { title: title.value, body: (editor.value?.getJSON() ?? { type: 'doc' }) as DocNode, cover, fields }
}

function loaded(draft: Draft) {
  version = draft.version
  cover = draft.cover_asset_id
  fields = draft.fields as Fields
}

onMounted(async () => {
  try {
    const doc = typeof route.query.doc === 'string' ? route.query.doc : (await getWork(current.id, workId.value)).master_document_id
    documentId.value = doc
    const draft = await getDraft(current.id, doc)
    loaded(draft)
    title.value = draft.title
    editor.value = new Editor({
      content: draft.body as never,
      extensions: [
        StarterKit.configure({
          heading: { levels: [2, 3] },
          code: false,
          codeBlock: false,
          link: { openOnClick: false, autolink: true, defaultProtocol: 'https', isAllowedUri: (url) => /^(https?:\/\/|mailto:)/i.test(url) },
        }),
        Placeholder.configure({ placeholder: t('edit.placeholder') }),
        PhoneFigure.configure({ assetUrl: (id) => assetUrl(current.id, id) }),
      ],
      editorProps: { attributes: { class: 'tp-doc phone-editor', 'aria-label': t('edit.body'), spellcheck: 'false' } },
      onUpdate: schedule,
    })
    status.value = 'saved'
  } catch (error) {
    status.value = 'error'
    await failed(error, t('edit.loadFailed'))
  }
})

function schedule() {
  changed = true
  status.value = 'pending'
  window.clearTimeout(timer)
  timer = window.setTimeout(() => void save(), 1200)
}

async function save(): Promise<boolean> {
  window.clearTimeout(timer)
  if (status.value !== 'pending' || !documentId.value) return status.value !== 'error'
  status.value = 'saving'
  try {
    loaded(await saveDraft(current.id, documentId.value, version, snapshot()))
    status.value = 'saved'
    return true
  } catch (error) {
    if (error instanceof ApiError && error.code === 'draft_conflict') return conflict()
    status.value = 'pending'
    await failed(error, t('edit.saveFailed'))
    return false
  }
}

/** Another device saved first: keep this text (over theirs) or load theirs. */
async function conflict(): Promise<boolean> {
  const alert = await alertController.create({
    header: t('edit.conflictTitle'),
    message: t('edit.conflictText'),
    buttons: [
      { text: t('edit.theirs'), role: 'theirs' },
      { text: t('edit.mine'), role: 'mine' },
    ],
  })
  await alert.present()
  const { role } = await alert.onDidDismiss()
  const latest = await getDraft(current.id, documentId.value)
  loaded(latest)
  if (role === 'mine') {
    status.value = 'pending'
    return save()
  }
  title.value = latest.title
  editor.value?.commands.setContent(latest.body as never, { emitUpdate: false })
  status.value = 'saved'
  return true
}

let finishing: Promise<void> | null = null

/** Save what is pending and record a revision (once, however many ways the page is left). */
function finish(): Promise<void> {
  finishing ??= (async () => {
    try {
      // Taken now: the editor may be gone once the save has answered.
      const final = snapshot()
      if (!(await save()) || !changed || !documentId.value) return
      changed = false
      try {
        const result = await createRevision(current.id, documentId.value, final, 'close', version, true)
        if (result.draft) loaded(result.draft)
      } catch {
        // The draft is saved; the revision is recorded the next time the work is saved.
      }
      await Promise.all(['work', 'works', 'draft'].map((key) => client.invalidateQueries({ queryKey: [key] })))
    } finally {
      finishing = null
    }
  })()
  return finishing
}

onIonViewWillLeave(() => void finish())
onBeforeUnmount(() => {
  void finish()
  editor.value?.destroy()
})

async function done() {
  await finish()
  if (ionRouter.canGoBack()) ionRouter.back()
  else ionRouter.navigate(backTo.value, 'back', 'replace')
}

async function addPhotos(event: Event) {
  const input = event.target as HTMLInputElement
  const files = [...(input.files ?? [])]
  input.value = ''
  for (const file of files) {
    uploading.value += 1
    try {
      const asset = await uploadAsset(current.id, file)
      editor.value?.chain().focus().insertContent({ type: 'figure', attrs: { assetId: asset.id, caption: '' } }).run()
    } catch (error) {
      await failed(error, t('edit.uploadFailed', { name: file.name }))
    } finally {
      uploading.value -= 1
    }
  }
  if (files.length) await client.invalidateQueries({ queryKey: ['assets'] })
}

const statusText = computed(() =>
  uploading.value ? t('edit.uploading') : status.value === 'saving' || status.value === 'pending' ? t('edit.saving') : status.value === 'saved' ? t('edit.saved') : '',
)
const active = (name: string, attrs?: Record<string, unknown>) => editor.value?.isActive(name, attrs) ?? false
</script>

<template>
  <Page :title="t('edit.title')" :back="backTo" :back-text="t('work.title')" plain>
    <template #end>
      <IonButton :strong="true" data-testid="phone-edit-done" @click="done">{{ t('common.done') }}</IonButton>
    </template>

    <div v-if="status === 'loading'" class="empty"><IonSpinner /></div>
    <div v-else class="editor">
      <IonTextarea
        v-model="title"
        :auto-grow="true"
        :rows="1"
        class="title"
        :placeholder="t('edit.titlePlaceholder')"
        :aria-label="t('edit.titleLabel')"
        data-testid="phone-edit-title"
        @ion-input="schedule"
      />
      <EditorContent v-if="editor" :editor="editor" class="body" data-testid="phone-edit-body" />
    </div>

    <template #footer>
      <IonFooter v-if="editor">
        <IonToolbar class="format">
          <div class="tools">
            <button type="button" :class="{ on: active('bold') }" :aria-label="t('edit.bold')" @click="editor.chain().focus().toggleBold().run()"><IconBold :size="22" /></button>
            <button type="button" :class="{ on: active('italic') }" :aria-label="t('edit.italic')" @click="editor.chain().focus().toggleItalic().run()"><IconItalic :size="22" /></button>
            <button type="button" :class="{ on: active('heading', { level: 2 }) }" :aria-label="t('edit.heading')" @click="editor.chain().focus().toggleHeading({ level: 2 }).run()"><IconH2 :size="22" /></button>
            <button type="button" :class="{ on: active('bulletList') }" :aria-label="t('edit.list')" @click="editor.chain().focus().toggleBulletList().run()"><IconList :size="22" /></button>
            <button type="button" :class="{ on: active('blockquote') }" :aria-label="t('edit.quote')" @click="editor.chain().focus().toggleBlockquote().run()"><IconQuote :size="22" /></button>
            <button type="button" :aria-label="t('edit.photo')" data-testid="phone-edit-photo" @click="picker?.click()"><IconPhoto :size="22" /></button>
            <IonNote class="state">{{ statusText }}</IonNote>
          </div>
          <input ref="picker" type="file" accept="image/png,image/jpeg,image/gif,image/webp" multiple hidden @change="addPhotos" />
        </IonToolbar>
      </IonFooter>
    </template>
  </Page>
</template>

<style scoped>
.editor {
  padding: 8px 20px 40px;
}

.title {
  --padding-start: 0;
  margin-bottom: 8px;
  font-size: 26px;
  font-weight: 700;
}

.body :deep(.phone-editor) {
  min-height: 50vh;
  outline: none;
}

.body :deep(p.is-editor-empty:first-child::before) {
  content: attr(data-placeholder);
  float: left;
  height: 0;
  color: var(--tp-label-secondary);
  pointer-events: none;
}

.body :deep(figure.ProseMirror-selectednode) {
  outline: 3px solid var(--ion-color-primary);
  border-radius: 8px;
}

.tools {
  display: flex;
  align-items: center;
  gap: 4px;
  padding: 0 8px;
}

.tools button {
  display: inline-grid;
  place-items: center;
  width: 40px;
  height: 40px;
  border: 0;
  border-radius: 8px;
  background: transparent;
  color: var(--ion-color-primary);
}

.tools button.on {
  background: var(--tp-fill);
}

.state {
  margin-left: auto;
  font-size: 13px;
}
</style>
