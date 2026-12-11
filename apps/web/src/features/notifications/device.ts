import { defineStore } from 'pinia'
import { ref } from 'vue'

import { systemNotifications, type SystemNotificationPermission } from '@/shared/native/notifications'

const KEY = 'thingprism.notifications.system'

function readEnabled(): boolean {
  try {
    return globalThis.localStorage?.getItem(KEY) !== '0'
  } catch {
    return true
  }
}

/**
 * Whether this device shows system notifications when ThingPrism is in the background. It is kept
 * in the browser, not on the server: the system grants the permission per device.
 */
export const useDeviceNotifications = defineStore('device-notifications', () => {
  const enabled = ref(readEnabled())
  const permission = ref<SystemNotificationPermission>(systemNotifications.permission())
  const support = systemNotifications.support()

  function setEnabled(value: boolean) {
    enabled.value = value
    try {
      globalThis.localStorage?.setItem(KEY, value ? '1' : '0')
    } catch {
      // Private mode: the choice lasts until the page closes.
    }
  }

  async function request(): Promise<SystemNotificationPermission> {
    permission.value = await systemNotifications.request()
    if (permission.value === 'granted') setEnabled(true)
    return permission.value
  }

  /** Read the permission again (the user may have changed it in the browser or system settings). */
  function check() {
    permission.value = systemNotifications.permission()
  }

  /** Whether a notice for the window in the background should go to the system now. */
  function canShow(): boolean {
    check()
    return enabled.value && permission.value === 'granted'
  }

  return { enabled, permission, support, setEnabled, request, check, canShow }
})
