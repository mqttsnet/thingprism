<script setup lang="ts">
import { useDevices } from '../api'
import { canStayAwake } from '../awake'
import AwakeSetting from './AwakeSetting.vue'

/** 设置 → 通用: the same setting as in the details of a computer, for the one the app runs on. */
const { here } = useDevices()
</script>

<template>
  <AwakeSetting v-if="here && canStayAwake(here)" :device="here" icon="sun" />
</template>
