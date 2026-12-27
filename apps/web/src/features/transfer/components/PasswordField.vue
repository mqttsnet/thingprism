<script setup lang="ts">
import { ref } from 'vue'

import { t } from '@/shared/i18n/text'
import IconButton from '@/shared/ui/IconButton.vue'
import TextField from '@/shared/ui/TextField.vue'

/** A password that can be looked at: a slip here would lock the file for good. */
defineProps<{ label: string; hint?: string; error?: string | null; autofocus?: boolean; autocomplete?: 'new-password' | 'off' }>()
const model = defineModel<string>({ required: true })
const shown = ref(false)
</script>

<template>
  <div class="password">
    <TextField
      v-model="model"
      :label="label"
      :hint="hint"
      :error="error"
      :type="shown ? 'text' : 'password'"
      :autofocus="autofocus"
      :autocomplete="autocomplete"
      maxlength="256"
    />
    <IconButton
      class="look"
      :icon="shown ? 'eyeoff' : 'eye'"
      :label="t(shown ? 'transfer.passwordHide' : 'transfer.passwordShow')"
      @click="shown = !shown"
    />
  </div>
</template>

<style scoped>
.password {
  position: relative;
}

.password :deep(input) {
  padding-right: 46px;
}

/* On the line of the input, which stands below a label of one line. */
.look {
  position: absolute;
  top: 27px;
  right: 4px;
}
</style>
