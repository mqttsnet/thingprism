import { IconCalendarEvent, IconListCheck } from '@tabler/icons-vue'
import type { RouteRecordRaw } from 'vue-router'

const routes: RouteRecordRaw[] = [
  {
    path: 'publish',
    name: 'publish',
    component: () => import('./pages/PublishPage.vue'),
    meta: { nav: { section: 'publish', label: '发布任务', order: 10, icon: IconListCheck } },
  },
  {
    path: 'publish/calendar',
    name: 'publish-calendar',
    component: () => import('./pages/CalendarPage.vue'),
    meta: { nav: { section: 'publish', label: '排期日历', order: 20, icon: IconCalendarEvent } },
  },
]

export default routes
