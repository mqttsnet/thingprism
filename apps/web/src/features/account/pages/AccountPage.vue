<script setup lang="ts">
import { IconMail } from '@tabler/icons-vue'
import { useQuery, useQueryClient } from '@tanstack/vue-query'
import { NButton, NCard, NPopconfirm, NTag, useMessage } from 'naive-ui'
import { computed, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'

import {
  oauthErrorMessage,
  PROVIDER_ICONS,
  PROVIDER_NAMES,
  startOAuth,
  useAuthProviders,
  withoutOAuthParams,
  type Identity,
  type OAuthProvider,
} from '@/app/auth/oauth'
import { useSession } from '@/app/auth/session'
import { api, ApiError, unwrap } from '@/shared/api/client'
import { formatDateTime, formatTime } from '@/shared/lib/format'
import PageHeader from '@/shared/ui/PageHeader.vue'

const session = useSession()
const route = useRoute()
const router = useRouter()
const message = useMessage()
const queryClient = useQueryClient()

const providers = useAuthProviders()
const identities = useQuery({
  queryKey: ['identities'],
  queryFn: () => unwrap(api.GET('/api/auth/identities')),
})

interface Method {
  id: OAuthProvider
  name: string
  identity: Identity | null
  /** The deployment still offers this provider; a bound account can be removed either way. */
  offered: boolean
}

const methods = computed<Method[]>(() => {
  const bound = new Map((identities.data.value ?? []).map((identity) => [identity.provider, identity]))
  const offered = (providers.data.value ?? []).map((p) => p.id)
  const ids = [...offered, ...[...bound.keys()].filter((id) => !offered.includes(id))]
  return ids.map((id) => ({ id, name: PROVIDER_NAMES[id], identity: bound.get(id) ?? null, offered: offered.includes(id) }))
})

// Back from Google or GitHub after binding.
const { oauth_linked: linked, oauth_error: failed } = route.query
if (typeof linked === 'string') {
  message.success(`已绑定 ${PROVIDER_NAMES[linked as OAuthProvider] ?? linked}，以后可以用它登录`)
}
if (typeof failed === 'string') message.error(oauthErrorMessage(failed), { duration: 8000 })
if (linked || failed) void router.replace({ query: withoutOAuthParams(route.query) })

const busy = ref<OAuthProvider | null>(null)

async function bind(provider: OAuthProvider) {
  busy.value = provider
  try {
    await startOAuth(provider, { link: true, redirect: route.path })
  } catch (error) {
    message.error(error instanceof ApiError ? error.message : '无法开始绑定，请稍后重试')
    busy.value = null
  }
}

async function unbind(method: Method) {
  busy.value = method.id
  try {
    await unwrap(api.DELETE('/api/auth/identities/{provider}', { params: { path: { provider: method.id } } }))
    await queryClient.invalidateQueries({ queryKey: ['identities'] })
    message.success(`已解除 ${method.name} 绑定`)
  } catch (error) {
    message.error(error instanceof ApiError ? error.message : '解除绑定失败')
  } finally {
    busy.value = null
  }
}
</script>

<template>
  <PageHeader title="账号与登录" :trail="[session.user?.display_name ?? '', '账号']" />
  <div class="sections">
    <NCard title="个人信息">
      <dl class="facts">
        <dt class="tp-muted">名称</dt>
        <dd>{{ session.user?.display_name }}</dd>
        <dt class="tp-muted">邮箱</dt>
        <dd>{{ session.user?.email }}</dd>
      </dl>
    </NCard>

    <NCard title="登录方式" data-testid="sign-in-methods">
      <p class="tp-muted intro">
        绑定后可以直接用对应的账号登录。Google 或 GitHub 账号里已验证的邮箱与上面的邮箱相同时，第一次用它登录会自动绑定。
      </p>
      <ul class="methods">
        <li class="method">
          <div class="who">
            <IconMail :size="22" stroke="1.6" />
            <div>
              <strong>邮箱和密码</strong>
              <div class="small tp-muted">{{ session.user?.email }}</div>
            </div>
          </div>
        </li>
        <li v-for="method in methods" :key="method.id" class="method" :data-testid="`method-${method.id}`">
          <div class="who">
            <component :is="PROVIDER_ICONS[method.id]" :size="22" stroke="1.6" />
            <div>
              <div class="line">
                <strong>{{ method.name }}</strong>
                <NTag v-if="method.identity" size="small" type="success" :bordered="false">已绑定</NTag>
                <NTag v-if="!method.offered" size="small" :bordered="false">管理员已关闭</NTag>
              </div>
              <div v-if="method.identity" class="small tp-muted">
                {{ method.identity.label }} · 绑定于 {{ formatDateTime(method.identity.created_at) }}
                <template v-if="method.identity.last_used_at"> · 上次登录 {{ formatTime(method.identity.last_used_at) }}</template>
              </div>
              <div v-else class="small tp-muted">未绑定</div>
            </div>
          </div>
          <NPopconfirm v-if="method.identity" @positive-click="unbind(method)">
            <template #trigger>
              <NButton size="small" secondary :loading="busy === method.id">解除绑定</NButton>
            </template>
            解除后不能再用这个 {{ method.name }} 账号登录，邮箱和密码不受影响。
          </NPopconfirm>
          <NButton
            v-else-if="method.offered"
            size="small"
            type="primary"
            secondary
            :loading="busy === method.id"
            :disabled="busy !== null && busy !== method.id"
            @click="bind(method.id)"
          >
            绑定
          </NButton>
        </li>
      </ul>
      <p v-if="providers.isSuccess.value && identities.isSuccess.value && !methods.length" class="tp-muted small none">
        管理员还没有开启 Google 或 GitHub 登录。
      </p>
    </NCard>
  </div>
</template>

<style scoped>
.sections {
  display: grid;
  gap: 16px;
  max-width: 920px;
}

.facts {
  display: grid;
  grid-template-columns: max-content 1fr;
  gap: 10px 24px;
  margin: 0;
}

.facts dd {
  margin: 0;
  overflow-wrap: anywhere;
}

.intro {
  margin: 0 0 4px;
  font-size: 13px;
}

.methods {
  margin: 0;
  padding: 0;
  list-style: none;
}

.method {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  padding: 14px 0;
  border-top: 1px solid var(--tp-border);
}

.method:first-child {
  border-top: 0;
}

.who {
  display: flex;
  align-items: center;
  gap: 12px;
  min-width: 0;
}

.line {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
}

.small {
  font-size: 12px;
  overflow-wrap: anywhere;
}

.none {
  margin: 8px 0 0;
}
</style>
