import { readFileSync, renameSync, writeFileSync } from 'node:fs'
import { join } from 'node:path'

import { expect } from '@playwright/test'

import type { Person } from './support'

/**
 * The stand-ins for the official programs in ThingPrism's container (server/tests/fake_tools),
 * steered through the folder both containers share.
 */
export interface ToolSettings {
  /** Who signs in next. */
  email: string
  plan: string
  /** Whether a device code has been confirmed on the website. */
  consent: boolean
}

interface Call {
  tool: string
  mode?: string
  argv: string[]
  cwd: string
  env: Record<string, string>
}

export class OfficialTools {
  constructor(private readonly folder: string) {}

  /** From now on they behave like this. */
  set(settings: Partial<ToolSettings>) {
    const file = join(this.folder, 'settings.json')
    writeFileSync(`${file}.part`, JSON.stringify(settings))
    renameSync(`${file}.part`, file)
  }

  /** How they were started, oldest first. */
  calls(tool: string): Call[] {
    let lines: string[]
    try {
      lines = readFileSync(join(this.folder, 'calls.jsonl'), 'utf8').trim().split('\n')
    } catch {
      return []
    }
    return lines.map((line) => JSON.parse(line) as Call).filter((call) => call.tool === tool)
  }
}

/** Somebody's own computer, called `desk`: another container with the stand-ins (stand-ins/bin/computer). */
export class OtherComputer {
  readonly tools: OfficialTools

  constructor(private readonly folder: string) {
    this.tools = new OfficialTools(folder)
  }

  /** Runs this in a terminal there, and says yes. */
  run(line: string) {
    writeFileSync(join(this.folder, 'line.part'), line)
    renameSync(join(this.folder, 'line.part'), join(this.folder, 'line'))
  }

  /** Connects it to the person's workspace with a link. Returns its id there, once its tools are known. */
  async connect(person: Person): Promise<string> {
    const devices = `/workspaces/${person.workspace}/devices`
    const { link } = await person.api.post<{ link: string }>(`${devices}/pairing`, {})
    this.run(`thingprism runner --join '${link}'`)
    let id = ''
    await expect
      .poll(async () => (id = (await person.api.get<{ id: string; name: string; tools: unknown[] }[]>(devices)).find((d) => d.name === 'desk' && d.tools.length)?.id ?? ''), {
        timeout: 30_000,
        message: 'the computer is connected and has said what is installed',
      })
      .not.toBe('')
    return id
  }

  /** What its terminals have shown. */
  terminal(): string {
    try {
      return readFileSync(join(this.folder, 'terminal'), 'utf8')
    } catch {
      return ''
    }
  }
}

/** An account of the stand-in Codex on this computer, signed in through the API with a code. Returns its id. */
export async function signInToCodex(
  person: Person,
  computer: { id: string; tools: OfficialTools },
  email: string,
  plan = 'plus',
  name = '',
): Promise<string> {
  computer.tools.set({ email, plan, consent: true })
  const path = `/workspaces/${person.workspace}/sign-ins`
  const { id, account_id } = await person.api.post<{ id: string; account_id: string }>(path, {
    provider: 'codex',
    method: 'device_code',
    name,
    device_id: computer.id,
  })
  await expect.poll(async () => (await person.api.get<{ state: string }>(`${path}/${id}`)).state, { timeout: 30_000 }).toBe('done')
  return account_id
}
