// Called by the desktop shell (src-tauri/src/main.rs) when the bundled server does not come up.
window.thingprismStartupFailed = (logPath) => {
  document.body.classList.add('failed')
  document.getElementById('status').textContent = '服务未能启动，请重新打开应用。'
  const detail = document.getElementById('detail')
  detail.textContent = `日志：${logPath}`
  detail.hidden = false
}
