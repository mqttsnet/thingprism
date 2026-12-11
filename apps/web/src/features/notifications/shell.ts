import type { ShellPart } from '@/app/shell'

import AnnouncementBanner from './components/AnnouncementBanner.vue'
import NotificationBell from './components/NotificationBell.vue'
import NotificationRelay from './components/NotificationRelay.vue'

export const header: ShellPart[] = [{ id: 'notification-bell', order: 10, component: NotificationBell }]

export const banners: ShellPart[] = [{ id: 'announcement-banner', order: 10, component: AnnouncementBanner }]

export const background: ShellPart[] = [{ id: 'notification-relay', order: 10, component: NotificationRelay }]
