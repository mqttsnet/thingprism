import { alertController, toastController } from '@ionic/vue'

import { errorText } from '@/shared/api/client'

/** A short message at the top of the screen. */
export async function toast(message: string, color: 'success' | 'danger' | 'medium' = 'medium'): Promise<void> {
  const item = await toastController.create({ message, duration: 2200, position: 'top', color })
  await item.present()
}

/** The server's message for a failed request (in Chinese), or `fallback`. */
export function failed(error: unknown, fallback: string): Promise<void> {
  return toast(errorText(error, fallback), 'danger')
}

/** An iOS alert with Cancel and one action; resolves true when the action was chosen. */
export async function confirm(options: {
  header: string
  message?: string
  action: string
  cancel: string
  destructive?: boolean
}): Promise<boolean> {
  const alert = await alertController.create({
    header: options.header,
    message: options.message,
    buttons: [
      { text: options.cancel, role: 'cancel' },
      { text: options.action, role: options.destructive ? 'destructive' : 'confirm' },
    ],
  })
  await alert.present()
  const { role } = await alert.onDidDismiss()
  return role === 'confirm' || role === 'destructive'
}
