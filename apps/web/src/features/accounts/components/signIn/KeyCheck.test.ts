import { flushPromises, mount } from '@vue/test-utils'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { ref } from 'vue'

import { emptyForm } from '../../signInForm'
import KeyCheck from './KeyCheck.vue'

const readKey = vi.fn()
const testKey = vi.fn()
vi.mock('@/features/gateway/api', () => ({ useGatewayApi: () => ({ readKey, testKey }) }))
vi.mock('@/features/gateway/makers', () => ({ useMakers: () => ({ nameOf: (id: string) => id, iconOf: () => undefined }) }))

const provider = {
  id: 'custom',
  kind: 'api',
  login_methods: ['api_key'],
  needs_base_url: true,
  options_schema: { properties: { speaks: { enum: ['chat', 'messages'], default: 'chat' } } },
} as never
const LISTED = { listed: true, models: [{ name: 'gpt-5.5', maker: 'openai' }, { name: 'gpt-5.5-mini', maker: 'openai' }, { name: 'bge-m3', maker: null, makes: 'embeddings' }], problem: null, help: null, fix: null, said: '' }
const WORKS = { works: true, problem: null, help: null, fix: null, model: 'gpt-5.5-mini', latency_ms: 900, said: '' }

function page() {
  const form = ref({ ...emptyForm(), apiKey: 'sk-canary', baseUrl: 'https://relay.test/v1' })
  const wrapper = mount(KeyCheck, {
    props: { provider, modelValue: form.value, 'onUpdate:modelValue': (value) => (form.value = value) },
    global: { stubs: { ModelPicker: { props: ['modelValue', 'models'], template: '<i class="picker">{{ modelValue }} of {{ models.length }}</i>' } } },
  })
  const press = async (name: string) => {
    await wrapper.findAll('button').find((b) => b.text().includes(name))!.trigger('click')
    await flushPromises()
  }
  return { form, wrapper, press }
}

describe('looking at a key before it is added', () => {
  beforeEach(() => {
    readKey.mockReset().mockResolvedValue(LISTED)
    testKey.mockReset().mockResolvedValue(WORKS)
  })

  it('sends nothing until a button is pressed', async () => {
    const { wrapper } = page()
    await flushPromises()
    expect(wrapper.text()).toContain('不会添加')
    expect(readKey).not.toHaveBeenCalled()
    expect(testKey).not.toHaveBeenCalled()
  })

  it('shows the models, and asks the one that costs little', async () => {
    const { wrapper, press } = page()
    await press('加载模型')
    expect(wrapper.text()).toContain('2 个模型能对话')
    expect(wrapper.text()).toContain('另有 1 个')
    expect(wrapper.get('.picker').text(), 'not the one that holds no conversation').toBe('gpt-5.5-mini of 3')
    await press('测试')
    expect(testKey.mock.calls[0]![0]).toMatchObject({ provider: 'custom', api_key: 'sk-canary', base_url: 'https://relay.test/v1', model: 'gpt-5.5-mini' })
    expect(wrapper.text()).toContain('能用，也会用工具')
  })

  it('forgets what it found when something is changed', async () => {
    const { form, wrapper, press } = page()
    await press('加载模型')
    form.value.apiKey = 'sk-another'
    await wrapper.setProps({ modelValue: { ...form.value } })
    expect(wrapper.find('.found').exists()).toBe(false)
  })

  it('says what is wrong, and sets the format right in one press', async () => {
    const wrong = { ...WORKS, problem: { code: 'try_other_format', text: '要用 Anthropic', params: { right: 'Anthropic' } }, fix: 'format', format: 'messages' }
    testKey.mockResolvedValueOnce(wrong)
    const { form, wrapper, press } = page()
    await press('加载模型')
    await press('测试')
    expect(wrapper.get('[role=alert]').text()).toContain('Anthropic')
    await press('改成 Anthropic 再测')
    expect(form.value.options).toEqual({ speaks: 'messages' })
    expect(testKey.mock.calls[1]![0]).toMatchObject({ options: { speaks: 'messages' }, model: 'gpt-5.5-mini' })
    expect(wrapper.text()).toContain('2 个模型能对话')
  })

  it('takes names by hand where there is no list', async () => {
    readKey.mockResolvedValue({ ...LISTED, listed: false, models: [], problem: { code: 'try_no_list', text: '没有列表', params: {} } })
    const { form, wrapper, press } = page()
    await press('加载模型')
    await wrapper.get('textarea').setValue('my-model, other')
    expect(form.value.models).toEqual(['my-model', 'other'])
    await press('测试')
    expect(testKey.mock.calls[0]![0]).toMatchObject({ model: 'my-model' })
  })

  it('keeps names typed by hand with the service they were typed for', async () => {
    const none = { ...LISTED, listed: false, models: [], problem: { code: 'try_no_list', text: '没有列表', params: {} } }
    readKey.mockResolvedValue(none)
    testKey.mockResolvedValueOnce({ ...WORKS, problem: { code: 'try_other_format', text: '要用 Anthropic', params: { right: 'Anthropic' } }, fix: 'format', format: 'messages' })
    const { form, wrapper, press } = page()
    await press('加载模型')
    await wrapper.get('textarea').setValue('my-model')
    await press('测试')
    await press('改成 Anthropic 再测')
    expect(testKey.mock.calls[1]![0], 'another format is the same service').toMatchObject({ options: { speaks: 'messages' }, model: 'my-model' })
    expect(form.value.models).toEqual(['my-model'])
    form.value = { ...form.value, baseUrl: 'https://another.test/v1' }
    await wrapper.setProps({ modelValue: form.value })
    await flushPromises()
    expect(form.value.models, 'nothing goes along that is not seen any more').toEqual([])
  })
})
