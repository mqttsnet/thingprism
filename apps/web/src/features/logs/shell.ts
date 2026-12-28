import type { ShellPart } from '@/app/shell'

import TraceLinks from './components/TraceLinks.vue'

/** Lets every error message on every page open the log of what failed. */
export const background: ShellPart[] = [{ id: 'trace-links', component: TraceLinks }]
