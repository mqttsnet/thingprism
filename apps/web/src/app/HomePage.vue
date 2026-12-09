<script setup lang="ts">
import { useQuery } from '@tanstack/vue-query'
import { IconBuildingStore, IconCalendar, IconDatabase, IconServer2, IconShieldCheck } from '@tabler/icons-vue'
import { NCard, NSkeleton } from 'naive-ui'
import { computed } from 'vue'
import { useRoute } from 'vue-router'

import { api, unwrap } from '@/shared/api/client'
import PageHeader from '@/shared/ui/PageHeader.vue'

import { useSession } from './auth/session'
import BrandLogo from './BrandLogo.vue'

const ROLE_LABELS: Record<string, string> = {
  owner: '所有者',
  admin: '管理员',
  operator: '运营',
  editor: '编辑',
  viewer: '只读',
}

const route = useRoute()
const session = useSession()
const workspace = computed(() => session.workspaces.find((w) => w.id === route.params.workspaceId))
const role = computed(() => ROLE_LABELS[workspace.value?.role ?? ''] ?? workspace.value?.role)
const health = useQuery({ queryKey: ['health'], queryFn: () => unwrap(api.GET('/api/health')) })
const today = new Intl.DateTimeFormat('zh-CN', { dateStyle: 'long' }).format(new Date())
</script>

<template>
  <PageHeader title="概览" :trail="[workspace?.name ?? '', '概览']">
    <template #actions>
      <span class="date-chip"><IconCalendar :size="18" stroke="1.6" />{{ today }}</span>
    </template>
  </PageHeader>

  <div class="dashboard">
    <div class="grid">
      <NCard class="welcome">
        <div class="welcome-body">
          <div>
            <p class="eyebrow">欢迎回来</p>
            <h2>{{ session.user?.display_name }}</h2>
            <p class="tp-muted">
              ThingPrism 以作品和修订为中心管理内容，再把选定的修订发布到各个平台。现在可以在「创作」里写图文作品、在「素材」里管理图片和视频，并把任何一个修订导出为网页包、Markdown 或纯文本；多平台发布会在后续里程碑开放。
            </p>
          </div>
          <div class="welcome-art" aria-hidden="true">
            <BrandLogo mark-only :height="96" />
          </div>
        </div>
      </NCard>

      <NCard class="role-card">
        <div class="role-body">
          <span class="tp-badge role-badge"><IconShieldCheck :size="24" stroke="1.6" /></span>
          <p>我的角色</p>
          <strong>{{ role }}</strong>
        </div>
      </NCard>

      <NCard class="stat">
        <div class="stat-body">
          <span class="tp-badge" style="background: var(--tp-secondary-soft); color: var(--tp-secondary)">
            <IconServer2 :size="24" stroke="1.6" />
          </span>
          <div>
            <p class="tp-muted">服务版本</p>
            <NSkeleton v-if="health.isPending.value" text style="width: 120px" />
            <template v-else-if="health.data.value">
              <strong>{{ health.data.value.version }}</strong>
              <p class="tp-muted small">commit {{ health.data.value.commit }}</p>
            </template>
          </div>
        </div>
      </NCard>

      <NCard class="stat">
        <div class="stat-body">
          <span class="tp-badge" style="background: var(--tp-primary-soft); color: var(--tp-primary)">
            <IconDatabase :size="24" stroke="1.6" />
          </span>
          <div>
            <p class="tp-muted">数据库</p>
            <NSkeleton v-if="health.isPending.value" text style="width: 160px" />
            <template v-else-if="health.data.value">
              <strong>{{ health.data.value.database }} · schema {{ health.data.value.schema_revision }}</strong>
              <p class="tp-muted small">迁移已就绪</p>
            </template>
          </div>
        </div>
      </NCard>

      <NCard class="stat">
        <div class="stat-body">
          <span class="tp-badge" style="background: var(--tp-success-soft); color: var(--tp-success)">
            <IconBuildingStore :size="24" stroke="1.6" />
          </span>
          <div>
            <p class="tp-muted">工作区</p>
            <strong>{{ session.workspaces.length }} 个</strong>
            <p class="tp-muted small">你可以访问的工作区</p>
          </div>
        </div>
      </NCard>
    </div>
  </div>
</template>

<style scoped>
.date-chip {
  display: inline-flex;
  align-items: center;
  gap: 8px;
  height: 36px;
  padding: 0 14px;
  border-radius: 7px;
  background: var(--tp-secondary-soft);
  color: var(--tp-secondary);
  font-weight: 600;
  font-size: 14px;
}

/* Columns follow the width of the content area, not the window: the sidebar may be open or not. */
.dashboard {
  container-type: inline-size;
}

.grid {
  display: grid;
  grid-template-columns: repeat(12, minmax(0, 1fr));
  gap: 24px;
}

.welcome {
  grid-column: span 8;
}

.role-card {
  grid-column: span 4;
}

.stat {
  grid-column: span 4;
}

p {
  margin: 0;
}

.welcome-body {
  display: flex;
  align-items: center;
  gap: 24px;
  min-height: 150px;
}

.eyebrow {
  font-size: 14px;
  font-weight: 600;
  color: var(--tp-primary);
}

h2 {
  margin: 4px 0 12px;
  font-size: 24px;
  font-weight: 700;
  color: var(--tp-text);
}

.welcome-body .tp-muted {
  max-width: 520px;
  line-height: 1.7;
}

.welcome-art {
  flex: none;
  display: grid;
  place-items: center;
  width: 168px;
  height: 168px;
  margin-left: auto;
  border-radius: 50%;
  background: radial-gradient(circle, var(--tp-primary-soft) 0%, var(--tp-secondary-soft) 70%, transparent 71%);
}

.role-card {
  background: var(--tp-primary);
  color: #fff;
}

.role-body {
  display: flex;
  flex-direction: column;
  justify-content: center;
  gap: 6px;
  min-height: 150px;
}

.role-body p {
  opacity: 0.9;
}

.role-body strong {
  font-size: 28px;
  font-weight: 700;
}

.role-badge {
  margin-bottom: 8px;
  background: rgba(255, 255, 255, 0.22);
  color: #fff;
}

.stat-body {
  display: flex;
  flex-direction: column;
  gap: 16px;
}

.stat-body strong {
  display: block;
  margin: 4px 0 2px;
  font-size: 20px;
  font-weight: 700;
  color: var(--tp-text);
}

.small {
  font-size: 13px;
}

@container (max-width: 900px) {
  .welcome,
  .role-card {
    grid-column: span 12;
  }

  .welcome-art {
    width: 120px;
    height: 120px;
  }

  .welcome-art img {
    height: 64px !important;
  }

  .role-body {
    flex-direction: row;
    align-items: center;
    gap: 16px;
    min-height: 0;
  }

  .role-badge {
    margin: 0;
  }

  .role-body strong {
    margin-left: auto;
    font-size: 22px;
  }
}

@container (max-width: 600px) {
  .stat {
    grid-column: span 12;
  }

  .welcome-art {
    display: none;
  }
}
</style>
