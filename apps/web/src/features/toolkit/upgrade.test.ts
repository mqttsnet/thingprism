import { beforeEach, describe, expect, it, vi } from 'vitest'

import { ApiError } from '@/shared/api/client'
import { pendingQuestion } from '@/shared/ui/dialogs'
import { currentToast } from '@/shared/ui/toast'

import type { ToolkitItem } from './api'
import { changedFiles, useToolkitActions } from './useToolkitActions'

const upgrade = vi.fn()
vi.mock('./api', () => ({ useToolkitApi: () => ({ upgrade }) }))

const item = (id: string) => ({ id, name: `技能 ${id}` }) as unknown as ToolkitItem
const renewed = (scripts: string[] = []) => ({ version: '2.0', last_update: { scripts } })
const refused = (code: string, files?: string[]) => new ApiError(409, code, '你改过其中 2 个文件，更新会换掉它们', files && { files }, undefined, { count: 2 })
const settle = () => new Promise((done) => setTimeout(done))

describe('updating skills', () => {
  beforeEach(() => {
    upgrade.mockReset()
    currentToast.value = null
  })

  it('asks nothing about one that is as it was installed', async () => {
    upgrade.mockResolvedValue(renewed())
    await useToolkitActions().upgrade([item('a')])
    expect(pendingQuestion.value).toBeNull()
    expect(upgrade.mock.calls).toEqual([['a']])
    expect(currentToast.value).toMatchObject({ tone: 'done', text: '「技能 a」已更新到 2.0' })
  })

  it('names what somebody has changed, and replaces it only when they say so', async () => {
    upgrade.mockRejectedValue(refused('toolkit_changed_here', ['SKILL.md', 'notes.md']))
    let asked = useToolkitActions().upgrade([item('a')])
    await settle()
    expect(pendingQuestion.value?.question).toMatchObject({ action: '用新的，我的放进备份', cancel: '先不更新' })
    expect(pendingQuestion.value?.question.description).toContain('SKILL.md、notes.md')
    pendingQuestion.value?.answer(null)
    await asked
    expect([upgrade.mock.calls.length, currentToast.value]).toEqual([1, null])

    asked = useToolkitActions().upgrade([item('a')])
    await settle()
    upgrade.mockResolvedValue(renewed(['go.sh']))
    pendingQuestion.value?.answer('')
    await asked
    expect(upgrade.mock.lastCall).toEqual(['a', true])
    expect(currentToast.value?.text).toContain('多了 1 个会运行的脚本')
  })

  it('leaves those alone among several, and says how many', async () => {
    upgrade.mockResolvedValueOnce(renewed()).mockRejectedValueOnce(refused('toolkit_maybe_changed')).mockResolvedValueOnce(renewed())
    await useToolkitActions().upgrade(['a', 'b', 'c'].map(item))
    expect(pendingQuestion.value).toBeNull()
    expect(currentToast.value?.text).toBe('已更新 2 个，1 个你改过，没有动')
  })

  it('tells other errors apart', () => {
    expect(changedFiles(refused('toolkit_changed_here', ['x']))).toEqual(['x'])
    expect(changedFiles(refused('toolkit_maybe_changed'))).toEqual([])
    expect(changedFiles(refused('toolkit_repo_limit'))).toBeNull()
    expect(changedFiles(new Error('x'))).toBeNull()
  })
})
