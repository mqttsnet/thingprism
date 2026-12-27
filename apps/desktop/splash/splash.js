// The page while the server starts. The shell opens it with the language of the interface (`?lang=en`).
const TEXTS = {
  'zh-CN': {
    starting: '正在启动…',
    failed: '没有启动起来',
    ended: '内置的服务自己退出了，日志最后写的是：',
    silent: '内置的服务一直没有响应，日志最后写的是：',
    again: '再试一次',
    log: '打开日志',
    quit: '退出',
  },
  en: {
    starting: 'Starting…',
    failed: 'ThingPrism did not start',
    ended: 'The built-in server ended by itself. The log ends with:',
    silent: 'The built-in server does not answer. The log ends with:',
    again: 'Try again',
    log: 'Open the log',
    quit: 'Quit',
  },
}
const language = new URLSearchParams(location.search).get('lang') === 'en' ? 'en' : 'zh-CN'
const texts = TEXTS[language]
const at = (id) => document.getElementById(id)

document.documentElement.lang = language
at('status').textContent = texts.starting

// Called by the shell (src-tauri/src/startup.rs) when the server does not come up. The links are taken by the
// shell (src-tauri/src/window.rs); no page gets a command for them.
window.thingprismStartupFailed = ({ ended, reason }) => {
  document.body.classList.add('failed')
  at('status').textContent = texts.failed
  at('why').textContent = ended ? texts.ended : texts.silent
  at('reason').textContent = reason
  for (const id of ['again', 'log', 'quit']) at(id).textContent = texts[id]
  at('failed').hidden = false
  at('again').focus()
}
