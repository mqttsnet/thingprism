import { useQuery, useQueryClient } from '@tanstack/vue-query'

import { api, unwrap, type Schemas } from '@/shared/api/client'

export type Backup = Schemas['BackupItem']
export type Backups = Schemas['BackupsOut']
export type BackupContents = Schemas['BackupContents']

const KEY = ['backups']
const named = (name: string) => ({ params: { path: { name } } })

export function useBackups() {
  return useQuery({ queryKey: KEY, queryFn: () => unwrap(api.GET('/api/backups')) })
}

export function useBackupApi() {
  const client = useQueryClient()
  async function after<T>(work: Promise<T>): Promise<T> {
    const result = await work
    void client.invalidateQueries({ queryKey: KEY })
    return result
  }
  return {
    setAutomatic: async (automatic: boolean) =>
      client.setQueryData(KEY, await unwrap(api.PUT('/api/backups/settings', { body: { automatic } }))),
    make: () => after(unwrap(api.POST('/api/backups'))),
    remove: (name: string) => after(unwrap(api.DELETE('/api/backups/{name}', named(name)))),
    /** Reads the whole file, which shows that it can be used. */
    look: (name: string) => unwrap(api.POST('/api/backups/{name}/look', named(name))),
    upload: (file: File) =>
      after(
        unwrap(
          api.POST('/api/backups/upload', {
            // The file itself, and not JSON; its size has no limit but the disk.
            body: file as never,
            bodySerializer: (body: unknown) => body as BodyInit,
            headers: { 'Content-Type': 'application/octet-stream' },
          } as never),
        ),
      ),
    unlock: (name: string, password: string) =>
      after(unwrap(api.POST('/api/backups/{name}/unlock', { ...named(name), body: { password } }))),
    download: async (name: string, body: Schemas['BackupDownload']): Promise<Blob> => {
      const { data, error, response } = await api.POST('/api/backups/{name}/download', { ...named(name), body, parseAs: 'blob' })
      return unwrap(Promise.resolve({ data: data as Blob | undefined, error, response }))
    },
    restore: (name: string, my_password: string) =>
      unwrap(api.POST('/api/backups/{name}/restore', { ...named(name), body: { my_password } })),
  }
}
