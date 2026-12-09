<script setup lang="ts">
import { IconArrowDown, IconArrowUp, IconGripVertical, IconPhotoOff, IconPhotoStar, IconTrash } from '@tabler/icons-vue'
import { NodeViewWrapper, nodeViewProps } from '@tiptap/vue-3'
import { computed, ref, watch } from 'vue'

import { canMoveFigure, moveFigure, type FigureOptions } from '../extensions/figure'

/** The editable view of a figure: image, caption field and its tools. */
const props = defineProps(nodeViewProps)
const options = computed(() => props.extension.options as FigureOptions)
const assetId = computed(() => String(props.node.attrs.assetId ?? ''))
const isCover = computed(() => options.value.cover() === assetId.value)
const broken = ref(false)
watch(assetId, () => (broken.value = false))

// The caption is committed as it is typed, except while an input method is composing: the
// half-finished pinyin must not reach the document (or the saved draft).
const caption = ref(String(props.node.attrs.caption ?? ''))
const composing = ref(false)
watch(
  () => props.node.attrs.caption,
  (value) => {
    if (!composing.value && value !== caption.value) caption.value = String(value ?? '')
  },
)

function commit() {
  if (caption.value !== props.node.attrs.caption) props.updateAttributes({ caption: caption.value })
}

function onInput(event: Event) {
  caption.value = (event.target as HTMLInputElement).value
  if (!composing.value && !(event as InputEvent).isComposing) commit()
}

function onCompositionEnd(event: CompositionEvent) {
  composing.value = false
  caption.value = (event.target as HTMLInputElement).value
  commit()
}

function position(): number | undefined {
  return props.getPos()
}

function move(direction: -1 | 1) {
  const pos = position()
  if (pos !== undefined) moveFigure(props.editor, pos, direction)
}

function canMove(direction: -1 | 1): boolean {
  const pos = position()
  return pos !== undefined && canMoveFigure(props.editor, pos, direction)
}

/** Enter in the caption continues writing below the figure. */
function continueBelow() {
  const pos = position()
  if (pos === undefined) return
  commit()
  const after = pos + props.node.nodeSize
  const next = props.editor.state.doc.nodeAt(after)
  const chain = props.editor.chain()
  if (next?.type.name !== 'paragraph') chain.insertContentAt(after, { type: 'paragraph' })
  chain.focus(after + 1).run()
}
</script>

<template>
  <NodeViewWrapper as="figure" class="figure" :class="{ selected }" :data-asset-id="assetId">
    <div class="frame">
      <div v-if="broken" class="missing">
        <IconPhotoOff :size="32" stroke="1.5" />
        <span>图片文件缺失。到「素材」里重新上传同一个文件即可恢复。</span>
      </div>
      <img v-else :src="options.assetUrl(assetId)" :alt="caption" draggable="false" @error="broken = true" />
      <span v-if="isCover" class="cover-badge">封面</span>
      <div class="tools" contenteditable="false">
        <span class="tool handle" draggable="true" data-drag-handle title="拖动以调整位置" aria-label="拖动以调整位置">
          <IconGripVertical :size="16" />
        </span>
        <button type="button" class="tool" title="上移" aria-label="上移图片" :disabled="!canMove(-1)" @click="move(-1)">
          <IconArrowUp :size="16" />
        </button>
        <button type="button" class="tool" title="下移" aria-label="下移图片" :disabled="!canMove(1)" @click="move(1)">
          <IconArrowDown :size="16" />
        </button>
        <button
          type="button"
          class="tool"
          :class="{ on: isCover }"
          :title="isCover ? '取消封面' : '设为封面'"
          :aria-label="isCover ? '取消封面' : '设为封面'"
          @click="options.setCover(isCover ? null : assetId)"
        >
          <IconPhotoStar :size="16" />
        </button>
        <button type="button" class="tool danger" title="删除图片" aria-label="删除图片" @click="deleteNode()">
          <IconTrash :size="16" />
        </button>
      </div>
    </div>
    <input
      class="caption"
      :value="caption"
      maxlength="500"
      placeholder="添加图注（可选）"
      aria-label="图注"
      @input="onInput"
      @compositionstart="composing = true"
      @compositionend="onCompositionEnd"
      @blur="commit"
      @keydown.enter.prevent="!composing && continueBelow()"
    />
  </NodeViewWrapper>
</template>

<style scoped>
.figure {
  margin: 1.2em 0;
  text-align: center;
}

.frame {
  position: relative;
  display: inline-block;
  max-width: 100%;
  border-radius: var(--tp-radius);
  outline: 2px solid transparent;
  outline-offset: 3px;
  transition: outline-color 0.15s;
}

.selected .frame,
.frame:hover {
  outline-color: var(--tp-secondary);
}

img {
  display: block;
  max-width: 100%;
  max-height: 520px;
  border-radius: var(--tp-radius);
}

.missing {
  display: grid;
  justify-items: center;
  gap: 8px;
  width: min(420px, 80vw);
  padding: 40px 24px;
  border: 1px dashed var(--tp-border);
  border-radius: var(--tp-radius);
  font-size: 14px;
  color: var(--tp-text-muted);
}

.cover-badge {
  position: absolute;
  top: 8px;
  left: 8px;
  padding: 2px 8px;
  border-radius: 999px;
  font-size: 12px;
  color: #fff;
  background: var(--tp-primary);
}

.tools {
  position: absolute;
  top: 8px;
  right: 8px;
  display: flex;
  gap: 2px;
  padding: 3px;
  border-radius: var(--tp-radius);
  background: var(--tp-surface);
  box-shadow: var(--tp-card-shadow);
  opacity: 0;
  transition: opacity 0.15s;
}

.frame:hover .tools,
.selected .tools,
.tools:focus-within {
  opacity: 1;
}

.tool {
  display: grid;
  place-items: center;
  width: 28px;
  height: 28px;
  padding: 0;
  border: 0;
  border-radius: 5px;
  background: none;
  color: var(--tp-text);
  cursor: pointer;
}

.tool:hover:not(:disabled) {
  background: var(--tp-secondary-soft);
}

.tool:disabled {
  opacity: 0.35;
  cursor: default;
}

.tool.on {
  color: var(--tp-primary);
}

.tool.danger:hover {
  color: var(--tp-error);
}

.handle {
  cursor: grab;
}

.caption {
  display: block;
  width: min(560px, 100%);
  margin: 8px auto 0;
  padding: 4px 8px;
  border: 1px solid transparent;
  border-radius: var(--tp-radius);
  background: none;
  font: inherit;
  font-size: 14px;
  color: var(--tp-text-muted);
  text-align: center;
}

.caption:hover {
  border-color: var(--tp-border);
}

.caption:focus {
  border-color: var(--tp-secondary);
  outline: none;
  color: var(--tp-text);
}
</style>
