export type Tab = 'run' | 'operations' | 'technical'

/** The technical log is about the whole server, whatever the workspace, so only whoever runs it reads it. */
export const mayReadTechnical = (platformRole: string | undefined) => platformRole === 'superadmin'

export function tabsFor(isAdmin: boolean, platformRole: string | undefined): Tab[] {
  const tabs: Tab[] = isAdmin ? ['run', 'operations'] : ['run']
  return mayReadTechnical(platformRole) ? [...tabs, 'technical'] : tabs
}
