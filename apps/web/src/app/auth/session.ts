import { defineStore } from 'pinia'
import { computed, ref } from 'vue'

import { ApiError, api, unwrap, type Schemas } from '@/shared/api/client'

type User = Schemas['UserOut']
type Workspace = Schemas['WorkspaceOut']
export type SetupForm = Schemas['SetupIn']
export type RegisterForm = Schemas['RegisterIn']
export type RegisterResult = Schemas['RegisterOut']

/** Who is logged in, which workspaces they belong to, and whether first-run setup is pending. */
export const useSession = defineStore('session', () => {
  const loaded = ref(false)
  const setupRequired = ref(false)
  const user = ref<User | null>(null)
  const workspaces = ref<Workspace[]>([])

  const defaultWorkspaceId = computed(() => workspaces.value[0]?.id ?? null)

  async function load(): Promise<void> {
    const status = await unwrap(api.GET('/api/setup'))
    setupRequired.value = status.required
    user.value = null
    workspaces.value = []
    if (!status.required) {
      try {
        user.value = await unwrap(api.GET('/api/auth/me'))
        workspaces.value = await unwrap(api.GET('/api/workspaces'))
      } catch (error) {
        if (!(error instanceof ApiError && error.status === 401)) throw error
      }
    }
    loaded.value = true
  }

  async function login(email: string, password: string): Promise<void> {
    await unwrap(api.POST('/api/auth/login', { body: { email, password } }))
    await load()
  }

  async function setup(form: SetupForm): Promise<void> {
    await unwrap(api.POST('/api/setup', { body: form }))
    await load()
  }

  /** Signs the new user in, unless the account waits for a platform admin's approval (`pending`). */
  async function register(form: RegisterForm): Promise<RegisterResult> {
    const result = await unwrap(api.POST('/api/register', { body: form }))
    if (!result.pending) await load()
    return result
  }

  async function logout(): Promise<void> {
    await unwrap(api.POST('/api/auth/logout'))
    await load()
  }

  return { loaded, setupRequired, user, workspaces, defaultWorkspaceId, load, login, setup, register, logout }
})
