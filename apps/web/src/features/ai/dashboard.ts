import type { DashboardPanel, SetupStep } from '@/app/dashboard'
import { api, unwrap } from '@/shared/api/client'

import AssistantCard from './components/AssistantCard.vue'

export const steps: SetupStep[] = [
  {
    id: 'ai-model',
    label: '接入 AI 模型',
    hint: '推荐 ThingRoute：一个 Key 用 Claude、GPT 等模型',
    order: 10,
    doneBy: 'admin',
    waitingHint: '需要管理员在设置中接入模型',
    check: async (workspaceId) =>
      (await unwrap(api.GET('/api/workspaces/{workspace_id}/ai/status', { params: { path: { workspace_id: workspaceId } } })))
        .available,
    action: { label: '去设置', to: (workspaceId) => ({ name: 'settings-models', params: { workspaceId } }) },
  },
]

export const panels: DashboardPanel[] = [
  { id: 'assistant', title: 'AI 助手', order: 20, minRole: 'editor', component: AssistantCard },
]
