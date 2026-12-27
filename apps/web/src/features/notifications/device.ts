import { defineStore } from 'pinia'
import { ref } from 'vue'

import { systemNotifications, type SystemNotificationPermission } from '@/shared/native/notifications'

/**
 * Whether the system lets this browser or app show notifications. The system decides that per device and
 * keeps it; here is only what it said last.
 */
export const useDeviceNotifications = defineStore('device-notifications', () => {
  const permission = ref<SystemNotificationPermission>('default')
  const support = systemNotifications.support()

  /** Ask again: the user may have changed it in the settings of the browser or system. */
  async function check(): Promise<SystemNotificationPermission> {
    return (permission.value = await systemNotifications.permission())
  }

  async function request(): Promise<SystemNotificationPermission> {
    return (permission.value = await systemNotifications.request())
  }

  return { permission, support, check, request }
})
