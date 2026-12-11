import { defineMessages } from '@/shared/i18n'

export default defineMessages({
  'zh-CN': {
    runners: {
      outdated: {
        tag: '需升级',
        text: '这台执行节点是 v{runner}，服务端是 v{server}，版本不同时可能连不上或用不了新功能。在那台电脑上执行 {pull}，再用添加时的命令重建容器（令牌和数据卷不变）；不用 Docker 的，把那里的 ThingPrism 更新到同一版本后重启执行节点。忘了命令可以「更换令牌」得到新命令。',
      },
    },
  },
  en: {
    runners: {
      outdated: {
        tag: 'Update needed',
        text: 'This runner is on v{runner} and the server on v{server}; on different versions it may fail to connect or miss new features. On its computer run {pull}, then recreate the container with the command it was added with (the token and data volume stay). Without Docker, update ThingPrism there to the same version and restart the runner. If the command is lost, 更换令牌 (new token) shows a new one.',
      },
    },
  },
})
