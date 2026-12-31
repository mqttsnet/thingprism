import type { ShellPart } from '@/app/shell'

import FloatingMetrics from './components/FloatingMetrics.vue'

/** Mounts the customizable floating live metrics pill in the workspace shell without editing AppShell. */
export const background: ShellPart[] = [{ id: 'floating-metrics', order: 40, component: FloatingMetrics }]
