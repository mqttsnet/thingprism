<script setup lang="ts">
import {
  actionSheetController,
  IonAvatar,
  IonItem,
  IonLabel,
  IonList,
  IonListHeader,
  IonNote,
  IonSegment,
  IonSegmentButton,
  IonSelect,
  IonSelectOption,
  useIonRouter,
} from '@ionic/vue'
import { IconBell, IconCheck, IconDeviceDesktop, IconDeviceMobile, IconDevices, IconServer, IconShieldCheck } from '@tabler/icons-vue'
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'

import { BUILD_VERSION } from '@/app/about'
import { useAppearance, type AppearanceMode } from '@/app/appearance'
import { useSession } from '@/app/auth/session'
import { ROLE_LABELS, type Role } from '@/app/roles'
import { IN_APP, setDesktopSite, switchServerUrl } from '@/app/phoneApp'
import { server } from '@/shared/api/server'
import { LOCALES, type Locale } from '@/shared/i18n'

import { setLocale } from '../i18n'
import Page from '../ui/Page.vue'
import { useCurrentWorkspace } from '../workspace'

/**
 * 我的: who is signed in, the workspace, security and devices, pairing, notifications, language
 * and appearance, the server (in the app), the computer pages, and sign out.
 */
const { t, locale } = useI18n()
const session = useSession()
const current = useCurrentWorkspace()
const appearance = useAppearance()
const ionRouter = useIonRouter()

const initial = computed(() => (session.user?.display_name.trim()[0] ?? '?').toUpperCase())
const roleLabel = (role: string) => (locale.value.startsWith('zh') ? (ROLE_LABELS[role as Role] ?? role) : t(`roles.${role}`))
const host = globalThis.location?.host ?? ''
const modes: AppearanceMode[] = ['auto', 'light', 'dark']
const LANGUAGE_NAMES: Record<Locale, string> = { 'zh-CN': '简体中文', en: 'English' }

function switchServer() {
  const url = switchServerUrl()
  if (url) window.location.href = url
}

function desktopSite() {
  setDesktopSite(true)
  window.location.href = current.id ? `/w/${current.id}?desktop=1` : '/?desktop=1'
}

async function logout() {
  const sheet = await actionSheetController.create({
    header: t('me.logoutText'),
    buttons: [
      { text: t('me.logout'), role: 'destructive' },
      { text: t('common.cancel'), role: 'cancel' },
    ],
  })
  await sheet.present()
  const { role } = await sheet.onDidDismiss()
  if (role !== 'destructive') return
  await session.logout()
  ionRouter.navigate('/login', 'root', 'replace')
}
</script>

<template>
  <Page :title="t('me.title')" large>
    <IonList inset class="list-inset profile-list">
      <IonItem router-link="/me/profile" detail data-testid="phone-me-profile">
        <IonAvatar slot="start" class="avatar">{{ initial }}</IonAvatar>
        <IonLabel>
          <h2 class="name">{{ session.user?.display_name }}</h2>
          <p>{{ session.user?.email }}</p>
        </IonLabel>
      </IonItem>
    </IonList>

    <IonListHeader class="group-title">{{ t('me.workspace') }}</IonListHeader>
    <IonList inset class="list-inset">
      <IonItem v-for="w in session.workspaces" :key="w.id" button :detail="false" @click="current.choose(w.id)">
        <IonLabel>{{ w.name }}<span class="detail-line">{{ roleLabel(w.role) }}</span></IonLabel>
        <IconCheck v-if="w.id === current.id" slot="end" :size="22" stroke="2.2" class="check" />
      </IonItem>
    </IonList>

    <IonListHeader class="group-title">{{ t('me.account') }}</IonListHeader>
    <IonList inset class="list-inset">
      <IonItem router-link="/me/security" detail>
        <span class="tile" style="background: var(--ion-color-success)"><IconShieldCheck :size="18" stroke="2" /></span>
        <IonLabel>{{ t('security.title') }}</IonLabel>
        <IonNote slot="end">{{ session.user?.mfa_enabled ? t('security.mfaOn') : '' }}</IonNote>
      </IonItem>
      <IonItem router-link="/me/devices" detail>
        <span class="tile" style="background: var(--ion-color-tertiary)"><IconDevices :size="18" stroke="2" /></span>
        <IonLabel>{{ t('devices.title') }}</IonLabel>
      </IonItem>
      <IonItem router-link="/me/phone" detail>
        <span class="tile" style="background: var(--ion-color-secondary)"><IconDeviceMobile :size="18" stroke="2" /></span>
        <IonLabel>{{ t('phone.title') }}</IonLabel>
      </IonItem>
      <IonItem router-link="/me/notifications" detail>
        <span class="tile" style="background: var(--ion-color-danger)"><IconBell :size="18" stroke="2" /></span>
        <IonLabel>{{ t('notify.title') }}</IonLabel>
      </IonItem>
    </IonList>

    <IonListHeader class="group-title">{{ t('me.preferences') }}</IonListHeader>
    <IonList inset class="list-inset">
      <IonItem>
        <IonSelect
          :value="locale"
          :label="t('me.language')"
          interface="action-sheet"
          :cancel-text="t('common.cancel')"
          @ion-change="setLocale($event.detail.value as Locale)"
        >
          <IonSelectOption v-for="l in LOCALES" :key="l" :value="l">{{ LANGUAGE_NAMES[l] }}</IonSelectOption>
        </IonSelect>
      </IonItem>
      <IonItem>
        <IonLabel>{{ t('me.appearance') }}</IonLabel>
        <IonSegment slot="end" :value="appearance.mode" class="appearance" @ion-change="appearance.set($event.detail.value as AppearanceMode)">
          <IonSegmentButton v-for="m in modes" :key="m" :value="m"><IonLabel>{{ t(`me.modes.${m}`) }}</IonLabel></IonSegmentButton>
        </IonSegment>
      </IonItem>
    </IonList>

    <IonListHeader class="group-title">{{ t('me.server') }}</IonListHeader>
    <IonList inset class="list-inset">
      <IonItem v-if="IN_APP" button detail @click="switchServer">
        <span class="tile" style="background: var(--ion-color-secondary)"><IconServer :size="18" stroke="2" /></span>
        <IonLabel>{{ t('common.switchServer') }}</IonLabel>
        <IonNote slot="end">{{ host }}</IonNote>
      </IonItem>
      <IonItem v-else>
        <span class="tile" style="background: var(--ion-color-secondary)"><IconServer :size="18" stroke="2" /></span>
        <IonLabel>{{ t('me.serverAddress') }}</IonLabel>
        <IonNote slot="end">{{ host }}</IonNote>
      </IonItem>
      <IonItem button detail data-testid="phone-desktop-site" @click="desktopSite">
        <span class="tile" style="background: var(--ion-color-medium)"><IconDeviceDesktop :size="18" stroke="2" /></span>
        <IonLabel>{{ t('me.desktop') }}<span class="detail-line">{{ t('me.desktopHint') }}</span></IonLabel>
      </IonItem>
    </IonList>

    <IonList inset class="list-inset">
      <IonItem button :detail="false" class="logout" data-testid="phone-logout" @click="logout">
        <IonLabel color="danger" class="ion-text-center">{{ t('me.logout') }}</IonLabel>
      </IonItem>
    </IonList>

    <p class="version muted">
      ThingPrism {{ BUILD_VERSION }}<template v-if="server.version && server.version !== BUILD_VERSION"> · {{ t('me.serverVersion', { version: server.version }) }}</template>
    </p>
  </Page>
</template>

<style scoped>
.profile-list {
  margin-top: 8px;
}

.avatar {
  display: grid;
  place-items: center;
  width: 56px;
  height: 56px;
  margin: 8px 14px 8px 0;
  background: var(--ion-color-primary);
  color: var(--ion-color-primary-contrast);
  font-size: 24px;
  font-weight: 600;
}

.name {
  font-size: 20px;
  font-weight: 600;
}

.check {
  color: var(--ion-color-primary);
}

.appearance {
  width: 190px;
}

.version {
  margin: 0 0 32px;
  font-size: 13px;
  text-align: center;
}
</style>
