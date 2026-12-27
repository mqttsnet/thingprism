import { api, unwrap, type Schemas } from '@/shared/api/client'
import { inWorkspace } from '@/shared/api/workspace'

type Input = Schemas['ScreenInput']
export type ScreenKey = NonNullable<Input['key']>

/** The server takes this much at a time. */
export const LONGEST = 20_000

/** What may be sent to one window, and in the order in which it was typed. */
export interface Typing {
  /** As the terminal in the page makes it of what is typed. */
  raw: (data: string) => void
  key: (key: ScreenKey) => void
  /** Pasted: where the program can tell, a line break in it sends nothing by itself. */
  text: (text: string) => void
}

/**
 * One request after the other: two at once could arrive the other way round. What is typed while one is
 * on its way goes together in the next. When one fails, what waits is dropped as well: half a command
 * must not arrive later, when somebody looks at something else.
 */
export function typingInto(send: (input: Input) => Promise<unknown>, failed: (error: unknown) => void): Typing {
  let waiting: Input[] = []
  let busy = false

  async function flush() {
    if (busy) return
    busy = true
    try {
      for (let next = waiting.shift(); next; next = waiting.shift()) await send(next)
    } catch (error) {
      waiting = []
      failed(error)
    } finally {
      busy = false
    }
  }

  function add(input: Input) {
    const last = waiting.at(-1)
    if (last?.raw && input.raw && last.raw.length + input.raw.length <= LONGEST) last.raw += input.raw
    else waiting.push(input)
    void flush()
  }

  return {
    raw(data) {
      for (let at = 0; at < data.length; at += LONGEST) add({ raw: data.slice(at, at + LONGEST) })
    },
    key: (key) => add({ key }),
    text: (text) => add({ text }),
  }
}

export function screenApi(workspaceId: string, instanceId: string) {
  const at = { params: inWorkspace(workspaceId, { instance_id: instanceId }) }
  return {
    url: `/api/workspaces/${encodeURIComponent(workspaceId)}/instances/${encodeURIComponent(instanceId)}/screen`,
    type: (body: Input) => unwrap(api.POST('/api/workspaces/{workspace_id}/instances/{instance_id}/screen/input', { ...at, body })),
    resize: (cols: number, rows: number) =>
      unwrap(api.POST('/api/workspaces/{workspace_id}/instances/{instance_id}/screen/size', { ...at, body: { cols, rows } })),
  }
}
