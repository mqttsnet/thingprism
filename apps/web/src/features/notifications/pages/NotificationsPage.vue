<script setup lang="ts">
import { IconDeviceDesktop } from '@tabler/icons-vue'
import { useQueryClient } from '@tanstack/vue-query'
import { NAlert, NButton, NCard, NSwitch, NTag, useMessage } from 'naive-ui'
import { computed, onMounted, ref } from 'vue'

import { useWorkspace } from '@/app/useWorkspace'
import { errorText } from '@/shared/api/client'
import { systemNotifications } from '@/shared/native/notifications'
import { currentShell, operatingSystem } from '@/shared/native/platform'

import { savePreferences, savePushPreferences, usePreferences, type Category } from '../api'
import { useDeviceNotifications } from '../device'

/**
 * What this member hears about, and how: every notification lands in the inbox; per category they
 * choose whether it pops up (a message in the page, a system notification in the background) and
 * whether it is mailed. System notifications are switched on per device.
 */
const { workspaceId, isAdmin } = useWorkspace()
const message = useMessage()
const queryClient = useQueryClient()
const prefs = usePreferences(workspaceId)
const device = useDeviceNotifications()
const saving = ref<string | null>(null)

const desktop = currentShell() === 'desktop'
const os = operatingSystem()
const origin = globalThis.location?.origin ?? ''
const SYSTEM_SETTINGS: Record<ReturnType<typeof operatingSystem>, string> = {
  mac: '「系统设置 → 通知 → ThingPrism」',
  windows: '「设置 → 系统 → 通知」',
  linux: '桌面环境的通知设置',
  other: '系统的通知设置',
}

onMounted(() => device.check())

const deviceState = computed(() => {
  if (device.support === 'unsupported') return 'unsupported'
  if (device.support === 'insecure') return 'insecure'
  if (device.permission === 'denied') return 'denied'
  if (device.permission === 'default') return 'ask'
  return 'granted'
})

async function allow() {
  const result = await device.request()
  if (result === 'granted') message.success('已允许系统通知')
  else if (result === 'denied') message.warning('通知被拒绝了，可以在浏览器的站点设置里改回来')
  else if (desktop) message.error('这个版本的桌面应用还不能发系统通知，请更新到最新版本')
}

function test() {
  const shown = systemNotifications.show({
    title: 'ThingPrism 测试通知',
    body: '系统通知可以正常显示。发布失败、账号要登录时，窗口不在前台也会这样提醒你。',
    tag: 'thingprism-test',
  })
  if (!shown) message.error('没有发出去，检查系统是否允许 ThingPrism 发通知')
  else if (desktop || os === 'mac') message.info(`没看到？检查${SYSTEM_SETTINGS[os]}和勿扰模式`)
}

async function toggle(key: Category, channel: 'push' | 'email', enabled: boolean) {
  const current = prefs.data.value
  if (!current) return
  const muted = current.categories
    .filter((c) => c.channels.includes(channel))
    .filter((c) => (c.key === key ? !enabled : !c[channel]))
    .map((c) => c.key)
  saving.value = `${key}:${channel}`
  try {
    const saved = channel === 'push' ? await savePushPreferences(workspaceId.value, muted) : await savePreferences(workspaceId.value, muted)
    queryClient.setQueryData(['notification-preferences', workspaceId.value], saved)
  } catch (error) {
    message.error(errorText(error, '保存失败'))
  } finally {
    saving.value = null
  }
}
</script>

<template>
  <div class="notifications">
    <NCard title="这台设备" size="small" data-testid="device-notifications">
      <template #header-extra>
        <NTag size="small" :bordered="false" type="info">
          <template #icon><IconDeviceDesktop :size="14" /></template>
          {{ desktop ? '桌面应用' : '浏览器' }}
        </NTag>
      </template>
      <p class="tp-muted intro">
        ThingPrism 在前台时，新通知在页面右上角弹出；窗口不在前台时，用系统通知提醒你<template v-if="desktop">（{{ os === 'mac' ? '通知中心' : '系统通知' }}，Dock 图标上显示未读数）</template>。
      </p>

      <NAlert v-if="deviceState === 'unsupported'" type="default" :bordered="false">这个浏览器不支持系统通知。可以用 Chrome、Edge、Safari、Firefox，或安装桌面版。</NAlert>
      <NAlert v-else-if="deviceState === 'insecure'" type="warning" :bordered="false">
        浏览器只在 HTTPS 或本机地址（localhost）下允许网页发系统通知，现在的地址是 <code>{{ origin }}</code>。
        请管理员为 ThingPrism 配置 HTTPS，或者使用桌面版。页面里的提示不受影响。
      </NAlert>
      <NAlert v-else-if="deviceState === 'denied'" type="warning" :bordered="false">
        <template v-if="desktop">系统阻止了 ThingPrism 的通知，请在{{ SYSTEM_SETTINGS[os] }}里打开。</template>
        <template v-else>浏览器阻止了这个网站的通知：点地址栏左侧的站点信息图标，把「通知」改为允许，再刷新页面。</template>
      </NAlert>
      <div v-else-if="deviceState === 'ask'" class="row">
        <div>
          <strong>允许系统通知</strong>
          <span class="tp-muted small">{{ desktop ? '让桌面应用通过系统发通知。' : '浏览器会询问一次，允许后才能在后台提醒你。' }}</span>
        </div>
        <NButton type="primary" data-testid="device-allow" @click="allow">允许</NButton>
      </div>
      <template v-else>
        <div class="row">
          <div>
            <strong>在这台设备上用系统通知提醒</strong>
            <span class="tp-muted small">
              只影响这台{{ desktop ? '电脑' : '浏览器' }}。横幅样式、声音和勿扰时间在{{ desktop ? SYSTEM_SETTINGS[os] : '系统的通知设置' }}里调整。
            </span>
          </div>
          <NSwitch :value="device.enabled" aria-label="在这台设备上用系统通知提醒" data-testid="device-switch" @update:value="device.setEnabled" />
        </div>
        <div class="row">
          <div>
            <strong>发一条测试通知</strong>
            <span class="tp-muted small">看看通知长什么样、会不会被勿扰模式挡住。</span>
          </div>
          <NButton secondary data-testid="device-test" @click="test">发送</NButton>
        </div>
      </template>
    </NCard>

    <NCard title="提醒方式" size="small" data-testid="notification-preferences">
      <template v-if="prefs.data.value">
        <p class="tp-muted intro">
          所有通知都会进入通知中心（右上角的铃铛）。下面选哪些要实时提醒你，哪些发邮件到
          <strong>{{ prefs.data.value.email }}</strong>；几分钟内的邮件合成一封。
        </p>
        <NAlert v-if="!prefs.data.value.mail_enabled" type="info" :bordered="false" class="alert">
          这个工作区还没有启用邮件服务，邮件这一列会在启用后生效。
          <RouterLink v-if="isAdmin" :to="{ name: 'settings-mail', params: { workspaceId } }">去设置邮件服务</RouterLink>
          <template v-else>请管理员在「设置 → 邮件服务」里配置。</template>
        </NAlert>
        <table class="matrix">
          <thead>
            <tr>
              <th scope="col">类别</th>
              <th scope="col">实时提醒</th>
              <th scope="col">邮件</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="c in prefs.data.value.categories" :key="c.key" data-testid="notification-category" :data-key="c.key">
              <th scope="row">
                <strong>{{ c.label }}</strong>
                <span class="tp-muted small">{{ c.description }}</span>
              </th>
              <td>
                <NSwitch
                  v-if="c.channels.includes('push')"
                  :value="c.push"
                  :loading="saving === `${c.key}:push`"
                  :aria-label="`${c.label} · 实时提醒`"
                  @update:value="(v: boolean) => toggle(c.key, 'push', v)"
                />
                <span v-else class="tp-muted">—</span>
              </td>
              <td>
                <NSwitch
                  v-if="c.channels.includes('email')"
                  :value="c.email"
                  :loading="saving === `${c.key}:email`"
                  :aria-label="`${c.label} · 邮件`"
                  @update:value="(v: boolean) => toggle(c.key, 'email', v)"
                />
                <span v-else class="tp-muted" title="这一类不发邮件">—</span>
              </td>
            </tr>
          </tbody>
        </table>
      </template>
    </NCard>
  </div>
</template>

<style scoped>
.notifications {
  display: grid;
  gap: 16px;
  max-width: 760px;
}

.intro {
  margin: 0 0 12px;
  font-size: 13px;
}

.alert {
  margin-bottom: 12px;
}

.row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 16px;
  padding: 10px 0;
  border-top: 1px solid var(--tp-border);
}

.row div,
.matrix th[scope='row'] {
  display: grid;
  gap: 2px;
}

.small {
  font-size: 12px;
  font-weight: 400;
}

.matrix {
  width: 100%;
  border-collapse: collapse;
}

.matrix th,
.matrix td {
  padding: 10px 8px;
  border-bottom: 1px solid var(--tp-border);
  text-align: left;
}

.matrix thead th {
  font-size: 12px;
  font-weight: 600;
  color: var(--tp-text-muted);
}

.matrix td,
.matrix thead th:not(:first-child) {
  width: 88px;
  text-align: center;
}

.matrix tbody tr:last-child th,
.matrix tbody tr:last-child td {
  border-bottom: 0;
}

code {
  font-size: 12px;
}
</style>
