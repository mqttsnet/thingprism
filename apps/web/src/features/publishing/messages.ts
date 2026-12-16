import { defineMessages } from '@/shared/i18n'

/**
 * Texts of the publishing area that are translated so far: why a job stopped when it is a reason
 * people look for (the platform's page changed), and paused platform queues. The rest of the area
 * is still Chinese; job messages are written by the server.
 */
export default defineMessages({
  'zh-CN': {
    publishing: {
      reason: {
        page_changed: '平台页面变了：{step}',
        pageChangedHint: '执行节点在平台的发布页上找不到要填的地方，这次没有发出。平台适配更新后可以直接重试。',
      },
      outcome: { page_changed: '平台页面变了' },
      pauses: {
        title: '{platform}的发布队列已暂停',
        page_changed: '平台页面变了：{step}',
        manual: '{name} 手动暂停',
        manualBySomeone: '管理员手动暂停',
        since: '{time} 起',
        waiting: '{count} 条发布在等，恢复后自动开始',
        none: '没有排队的发布',
        hint: '暂停期间这个平台的到期发布都会等着，什么都不会丢。确认适配已经更新、平台恢复正常后再恢复。',
        resume: '恢复',
        resumeTitle: '恢复{platform}的发布队列？',
        resumeText: '{count} 条排队的发布会马上开始。如果平台页面还没修好，它们会再次失败，队列可能再次暂停。',
        resumed: '已恢复{platform}的发布队列',
        pause: '暂停这个平台',
        pauseTitle: '暂停{platform}的发布队列？',
        pauseText: '这个平台到期的发布会等着，直到恢复。正在执行的会做完。其他平台照常发布。',
        paused: '已暂停{platform}的发布队列',
        failed: '操作失败，请稍后重试',
        cancel: '取消',
      },
    },
  },
  en: {
    publishing: {
      reason: {
        page_changed: 'Platform page changed: {step}',
        pageChangedHint:
          "The runner could not find what it fills in on the platform's publishing page, so nothing was sent. Retry once the adapter is updated.",
      },
      outcome: { page_changed: 'Platform page changed' },
      pauses: {
        title: 'Publishing to {platform} is paused',
        page_changed: 'Platform page changed: {step}',
        manual: 'Paused by {name}',
        manualBySomeone: 'Paused by an admin',
        since: 'since {time}',
        waiting: '{count} posts waiting; they start once resumed',
        none: 'No posts waiting',
        hint: "While paused, this platform's due posts wait and nothing is lost. Resume once the adapter is updated and the platform works again.",
        resume: 'Resume',
        resumeTitle: 'Resume publishing to {platform}?',
        resumeText: '{count} waiting posts start right away. If the platform page is still broken they fail again, and the queue may pause again.',
        resumed: 'Publishing to {platform} resumed',
        pause: 'Pause this platform',
        pauseTitle: 'Pause publishing to {platform}?',
        pauseText: "This platform's due posts wait until it is resumed. Posts already running finish. Other platforms carry on.",
        paused: 'Publishing to {platform} paused',
        failed: 'That did not work, please try again',
        cancel: 'Cancel',
      },
    },
  },
})
