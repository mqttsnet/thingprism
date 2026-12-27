import { defineStore } from 'pinia'
import { shallowRef } from 'vue'

import type { CustomTool } from './api'

/**
 * Adding a tool or changing one starts at 添加账号, at an account of it and in the details of a computer.
 * They open the same sheet, mounted once in the frame (./shell.ts).
 */
export type CustomToolRequest =
  | { kind: 'add'; deviceId?: string }
  | { kind: 'edit'; deviceId: string; provider: CustomTool['provider'] }

export const useCustomToolFlow = defineStore('custom-tool-flow', () => {
  const request = shallowRef<CustomToolRequest | null>(null)
  const open = (next: CustomToolRequest) => (request.value = next)
  const close = () => (request.value = null)
  return { request, open, close }
})
