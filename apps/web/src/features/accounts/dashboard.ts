import type { SetupStep } from '@/app/dashboard'
import { api, unwrap } from '@/shared/api/client'

export const steps: SetupStep[] = [
  {
    id: 'first-account',
    label: '添加平台账号',
    hint: '登录一次，之后发布由执行节点自动完成',
    order: 60,
    doneBy: 'admin',
    waitingHint: '管理员添加平台账号后就可以发布',
    check: async (workspaceId) =>
      (await unwrap(api.GET('/api/workspaces/{workspace_id}/accounts', { params: { path: { workspace_id: workspaceId } } }))).length > 0,
    action: { label: '添加账号', to: (workspaceId) => ({ name: 'accounts', params: { workspaceId }, query: { add: '1' } }) },
  },
]
