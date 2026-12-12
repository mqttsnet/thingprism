<script setup lang="ts">
import {
  IconArrowBackUp,
  IconArrowForwardUp,
  IconBlockquote,
  IconBold,
  IconClearFormatting,
  IconH2,
  IconH3,
  IconItalic,
  IconLink,
  IconList,
  IconListNumbers,
  IconPhotoPlus,
  IconSeparatorHorizontal,
  IconStrikethrough,
  IconUnderline,
} from '@tabler/icons-vue'
import type { Editor } from '@tiptap/vue-3'
import { NButton, NInput, NPopover } from 'naive-ui'
import { computed, ref, type Component } from 'vue'

/** Formatting buttons above the editor. Each shows its shortcut in the tooltip. */
const props = defineProps<{ editor: Editor; uploading: number }>()
const emit = defineEmits<{ image: [] }>()

const mod = /Mac|iPhone|iPad/.test(navigator.platform) ? '⌘' : 'Ctrl+'

interface Tool {
  key: string
  label: string
  icon: Component
  active?: () => boolean
  enabled?: () => boolean
  run: () => void
}

const chain = () => props.editor.chain().focus()

const groups = computed<Tool[][]>(() => [
  [
    {
      key: 'undo',
      label: `撤销（${mod}Z）`,
      icon: IconArrowBackUp,
      enabled: () => props.editor.can().undo(),
      run: () => chain().undo().run(),
    },
    {
      key: 'redo',
      label: `重做（${mod}⇧Z）`,
      icon: IconArrowForwardUp,
      enabled: () => props.editor.can().redo(),
      run: () => chain().redo().run(),
    },
  ],
  [
    {
      key: 'h2',
      label: '小标题',
      icon: IconH2,
      active: () => props.editor.isActive('heading', { level: 2 }),
      run: () => chain().toggleHeading({ level: 2 }).run(),
    },
    {
      key: 'h3',
      label: '三级标题',
      icon: IconH3,
      active: () => props.editor.isActive('heading', { level: 3 }),
      run: () => chain().toggleHeading({ level: 3 }).run(),
    },
  ],
  [
    {
      key: 'bold',
      label: `加粗（${mod}B）`,
      icon: IconBold,
      active: () => props.editor.isActive('bold'),
      run: () => chain().toggleBold().run(),
    },
    {
      key: 'italic',
      label: `斜体（${mod}I）`,
      icon: IconItalic,
      active: () => props.editor.isActive('italic'),
      run: () => chain().toggleItalic().run(),
    },
    {
      key: 'underline',
      label: `下划线（${mod}U）`,
      icon: IconUnderline,
      active: () => props.editor.isActive('underline'),
      run: () => chain().toggleUnderline().run(),
    },
    {
      key: 'strike',
      label: '删除线',
      icon: IconStrikethrough,
      active: () => props.editor.isActive('strike'),
      run: () => chain().toggleStrike().run(),
    },
    {
      key: 'clear',
      label: '清除格式',
      icon: IconClearFormatting,
      run: () => chain().unsetAllMarks().clearNodes().run(),
    },
  ],
  [
    {
      key: 'bullet',
      label: '无序列表',
      icon: IconList,
      active: () => props.editor.isActive('bulletList'),
      run: () => chain().toggleBulletList().run(),
    },
    {
      key: 'ordered',
      label: '有序列表',
      icon: IconListNumbers,
      active: () => props.editor.isActive('orderedList'),
      run: () => chain().toggleOrderedList().run(),
    },
    {
      key: 'quote',
      label: '引用',
      icon: IconBlockquote,
      active: () => props.editor.isActive('blockquote'),
      run: () => chain().toggleBlockquote().run(),
    },
    {
      key: 'rule',
      label: '分隔线',
      icon: IconSeparatorHorizontal,
      run: () => chain().setHorizontalRule().run(),
    },
  ],
])

// Links: http, https and mailto only (the server drops anything else).
const linkOpen = ref(false)
const href = ref('')
const linkError = ref('')

function openLink(show: boolean) {
  linkOpen.value = show
  if (!show) return
  href.value = String(props.editor.getAttributes('link').href ?? '')
  linkError.value = ''
}

function applyLink() {
  let value = href.value.trim()
  if (!value) {
    chain().extendMarkRange('link').unsetLink().run()
    linkOpen.value = false
    return
  }
  if (!/^[a-z][a-z0-9+.-]*:/i.test(value)) value = value.includes('@') ? `mailto:${value}` : `https://${value}`
  if (!/^(https?:\/\/|mailto:)/i.test(value)) {
    linkError.value = '只支持 http、https 和 mailto 链接'
    return
  }
  if (props.editor.state.selection.empty && !props.editor.isActive('link')) {
    chain().insertContent({ type: 'text', text: value, marks: [{ type: 'link', attrs: { href: value } }] }).run()
  } else {
    chain().extendMarkRange('link').setLink({ href: value }).run()
  }
  linkOpen.value = false
}

defineExpose({ openLink: () => openLink(true) })
</script>

<template>
  <div class="toolbar" role="toolbar" aria-label="格式">
    <template v-for="(group, index) in groups" :key="index">
      <span v-if="index > 0" class="divider" aria-hidden="true" />
      <button
        v-for="tool in group"
        :key="tool.key"
        type="button"
        class="tool"
        :class="{ active: tool.active?.() }"
        :title="tool.label"
        :aria-label="tool.label"
        :aria-pressed="tool.active ? tool.active() : undefined"
        :disabled="tool.enabled ? !tool.enabled() : false"
        @mousedown.prevent
        @click="tool.run()"
      >
        <component :is="tool.icon" :size="18" stroke="1.8" />
      </button>
    </template>
    <span class="divider" aria-hidden="true" />
    <NPopover trigger="manual" :show="linkOpen" placement="bottom" @clickoutside="linkOpen = false">
      <template #trigger>
        <button
          type="button"
          class="tool"
          :class="{ active: editor.isActive('link') }"
          :title="`链接（${mod}K）`"
          aria-label="链接"
          @mousedown.prevent
          @click="openLink(!linkOpen)"
        >
          <IconLink :size="18" stroke="1.8" />
        </button>
      </template>
      <form class="link-form" @submit.prevent="applyLink">
        <NInput v-model:value="href" placeholder="https://… 或邮箱地址，留空则移除链接" autofocus size="small" />
        <NButton attr-type="submit" type="primary" size="small">确定</NButton>
      </form>
      <p v-if="linkError" class="link-error">{{ linkError }}</p>
    </NPopover>
    <button type="button" class="tool wide" title="插入图片（也可以直接粘贴或拖入）" @mousedown.prevent @click="emit('image')">
      <IconPhotoPlus :size="18" stroke="1.8" />
      <span>{{ uploading ? `上传中（${uploading}）` : '图片' }}</span>
    </button>
  </div>
</template>

<style scoped>
.toolbar {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 2px;
}

.divider {
  width: 1px;
  height: 20px;
  margin: 0 6px;
  background: var(--tp-border);
}

.tool {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  gap: 4px;
  min-width: 32px;
  height: 32px;
  padding: 0 6px;
  border: 0;
  border-radius: var(--tp-radius);
  background: none;
  color: var(--tp-text);
  font: inherit;
  font-size: 13px;
  cursor: pointer;
}

.tool:hover:not(:disabled) {
  background: var(--tp-secondary-soft);
}

.tool.active {
  color: var(--tp-secondary);
  background: var(--tp-secondary-soft);
}

.tool:disabled {
  opacity: 0.35;
  cursor: default;
}

.tool.wide {
  padding: 0 10px;
}

.link-form {
  display: flex;
  gap: 8px;
  width: min(340px, calc(100vw - 56px));
}

@media (max-width: 760px) {
  .toolbar {
    flex-wrap: nowrap;
    overflow-x: auto;
    scrollbar-width: none;
  }

  .tool {
    flex: none;
    min-width: 36px;
    height: 36px;
  }

  .divider {
    flex: none;
  }
}

.link-error {
  margin: 6px 0 0;
  font-size: 12px;
  color: var(--tp-error);
}
</style>
