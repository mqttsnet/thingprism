import { toCsv } from '@/shared/lib/csv'

import { COLUMNS, LIMITS, type Field } from './accountLines'

export const TEMPLATE_FILE = '批量添加平台账号-模板.csv'

/** How to fill each column, shown in the import dialog and written into the template. */
export const COLUMN_HELP: Record<Field, { required: boolean; help: string }> = {
  platform: { required: true, help: '平台名称、简称或英文 ID，例如「抖音」' },
  name: { required: true, help: `账号在 ThingPrism 里叫什么，最多 ${LIMITS.name} 个字；同一平台不能重名` },
  platform_uid: { required: false, help: '平台上的账号 ID，用来认出同一个账号。先把这一列设成「文本」格式，长数字才不会变成 1.23E+15' },
  tags: { required: false, help: `多个用顿号或逗号隔开，最多 ${LIMITS.tags} 个，每个最多 ${LIMITS.tag} 个字` },
  notes: { required: false, help: `最多 ${LIMITS.notes} 个字` },
  proxy: { required: false, help: '「代理」页里的代理名称或 主机:端口；写「直连」表示不用代理；空着就用导入时选的默认代理' },
  owner: { required: false, help: '成员的名字或邮箱' },
  runner: { required: false, help: '执行节点的名称；空着就用导入时选的默认节点' },
}

/**
 * A CSV file to fill in: the title row the import reads, then instructions and two examples on
 * rows starting with #, which the import never reads. The examples are placeholders, and there is
 * no column for passwords, cookies or tokens: accounts are added logged out and logged in one by
 * one. UTF-8 with a byte-order mark, like the export, so Excel shows the Chinese correctly.
 */
export function accountTemplate(platforms: { name: string }[]): string {
  const names = platforms.map((p) => p.name)
  const [one = '抖音', two = one] = names
  const required = COLUMNS.filter((c) => COLUMN_HELP[c.field].required).map((c) => `「${c.label}」`)
  const note = (text: string) => [`# ${text}`]
  return toCsv([
    COLUMNS.map((c) => c.label),
    note('以 # 开头的行是说明和示例，导入时不会读取，可以留着也可以删掉。在标题下面每行填一个账号。'),
    note(`${required.join('和')}必须填写，其余可以空着。`),
    note(`平台：填这个工作区里的平台：${names.length ? names.join('、') : '（还没有可用的平台）'}。`),
    ...COLUMNS.filter((c) => c.field !== 'platform').map((c) => note(`${c.label}：${COLUMN_HELP[c.field].help}。`)),
    note('不要在表格里填密码、Cookie 或验证码：账号添加后在列表里逐个登录。'),
    note('下面两行是示例：去掉开头的 # 才会导入，示例里的名称和代理都要换成你自己的。'),
    [`#${one}`, '示例-美食号', 'example_001', '示例标签、重点', '示例备注', '直连', '', ''],
    [`#${two}`, '示例-家居号', 'example_002', '示例标签', '', '示例代理', '示例成员', '示例节点'],
  ])
}
