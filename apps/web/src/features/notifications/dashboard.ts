import type { DashboardPanel } from '@/app/dashboard'

import AnnouncementsPanel from './components/AnnouncementsPanel.vue'

export const panels: DashboardPanel[] = [{ id: 'announcements', title: '公告与提醒', order: 1, component: AnnouncementsPanel }]
