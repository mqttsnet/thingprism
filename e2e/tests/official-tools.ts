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

  /** What its terminals have shown. */
  terminal(): string {
    try {
      return readFileSync(join(this.folder, 'terminal'), 'utf8')
    } catch {
      return ''
    }
  }
}

/** An account of the stand-in Codex, signed in through the API with a code. Returns its id. */
export async function signInToCodex(
  person: Person,
  tools: OfficialTools,
  email: string,
  plan = 'plus',
  name = '',
  device_id?: string,
): Promise<string> {
  tools.set({ email, plan, consent: true })
  const path = `/workspaces/${person.workspace}/sign-ins`
  // The computer is there a moment after the workspace.
  await expect
    .poll(async () => (await person.api.get<{ tools: unknown[] }[]>(`/workspaces/${person.workspace}/devices`))[0]?.tools.length ?? 0, { timeout: 20_000 })
    .toBeGreaterThan(0)
  const { id, account_id } = await person.api.post<{ id: string; account_id: string }>(path, { provider: 'codex', method: 'device_code', name, device_id })
  await expect.poll(async () => (await person.api.get<{ state: string }>(`${path}/${id}`)).state, { timeout: 30_000 }).toBe('done')
  return account_id
}
