import { IconBookmarks, IconWorldSearch } from '@tabler/icons-vue'
import type { RouteRecordRaw } from 'vue-router'

const routes: RouteRecordRaw[] = [
  {
    path: 'sources',
    name: 'sources',
    component: () => import('./pages/SourcesPage.vue'),
    meta: { nav: { section: 'library', label: '资料', order: 20, icon: IconBookmarks } },
  },
  {
    path: 'search',
    name: 'settings-search',
    component: () => import('./pages/SearchSettingsPage.vue'),
    meta: {
      settings: {
        group: 'workspace',
        label: '联网搜索',
        order: 20,
        icon: IconWorldSearch,
        minRole: 'admin',
        description: '在「资料」和 AI 助手里搜索网页时使用的服务。只发送搜索词，不抓取平台站内内容。',
      },
    },
  },
]

export default routes
