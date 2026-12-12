/**
 * The mobile shell's own pages: pick the ThingPrism server to connect to, and what to do when it
 * cannot be reached (Capacitor's server.errorPath). Once connected, the app shows that server's web
 * UI, which signs in with its own cookie as a browser does. No build step: Capacitor injects its
 * bridge as window.Capacitor, and the native plugins are reached through Capacitor.Plugins.
 */
;(function () {
  const STORE_KEY = 'servers'
  const LOCAL_KEY = 'thingprism.servers'
  const MAX_SERVERS = 5
  const cap = window.Capacitor
  const plugins = (cap && cap.Plugins) || {}
  const native = Boolean(cap && cap.isNativePlatform && cap.isNativePlatform())

  /** Saved servers, most recently used first: [{ origin, version, usedAt }]. */
  async function readServers() {
    let raw = null
    try {
      if (native && plugins.Preferences) raw = (await plugins.Preferences.get({ key: STORE_KEY })).value
      else raw = window.localStorage.getItem(LOCAL_KEY)
    } catch {
      raw = null
    }
    try {
      const list = JSON.parse(raw || '[]')
      return Array.isArray(list) ? list.filter((s) => s && typeof s.origin === 'string') : []
    } catch {
      return []
    }
  }

  async function writeServers(list) {
    const value = JSON.stringify(list.slice(0, MAX_SERVERS))
    try {
      if (native && plugins.Preferences) await plugins.Preferences.set({ key: STORE_KEY, value })
      else window.localStorage.setItem(LOCAL_KEY, value)
    } catch {
      // Not remembered: the user types the address again next time.
    }
  }

  /** The origin the user means: a scheme is added when missing, http for LAN addresses. */
  function normalize(input) {
    let text = String(input || '').trim()
    if (!text) return null
    if (!/^[a-z][a-z0-9+.-]*:\/\//i.test(text)) {
      const authority = text.split('/')[0]
      const host = authority.replace(/:\d+$/, '')
      const lan =
        /^(\d{1,3}\.){3}\d{1,3}$/.test(host) ||
        host === 'localhost' ||
        host.endsWith('.local') ||
        host.endsWith('.lan') ||
        /:\d+$/.test(authority)
      text = (lan ? 'http://' : 'https://') + text
    }
    let url
    try {
      url = new URL(text)
    } catch {
      return null
    }
    if (url.protocol !== 'http:' && url.protocol !== 'https:') return null
    return url.origin
  }

  /** The server's /api/health, or an Error saying in Chinese why it is not a ThingPrism server. */
  async function probe(origin) {
    const url = `${origin}/api/health`
    let status
    let data
    try {
      if (native && plugins.CapacitorHttp) {
        // Natively, so the page's origin (capacitor://localhost) does not need CORS from the server.
        const response = await plugins.CapacitorHttp.get({
          url,
          headers: { Accept: 'application/json' },
          connectTimeout: 8000,
          readTimeout: 8000,
        })
        status = response.status
        data = typeof response.data === 'string' ? JSON.parse(response.data) : response.data
      } else {
        const response = await fetch(url, { headers: { Accept: 'application/json' } })
        status = response.status
        data = await response.json()
      }
    } catch {
      throw new Error('连不上这个地址，请检查地址和网络')
    }
    if (status !== 200 || !data || typeof data.version !== 'string') {
      throw new Error('这个地址不是 ThingPrism 服务器')
    }
    return data
  }

  function open(origin, replace) {
    const target = `${origin}/`
    if (replace) window.location.replace(target)
    else window.location.href = target
  }

  async function remember(origin, version) {
    const servers = (await readServers()).filter((s) => s.origin !== origin)
    servers.unshift({ origin, version, usedAt: Date.now() })
    await writeServers(servers)
  }

  async function connectPage() {
    const params = new URLSearchParams(window.location.search)
    const servers = await readServers()
    // Started normally: go straight back to the last server. An unreachable one shows error.html.
    if (!params.has('switch') && servers[0]) {
      open(servers[0].origin, true)
      return
    }

    const form = document.getElementById('connect')
    const input = document.getElementById('address')
    const submit = document.getElementById('submit')
    const message = document.getElementById('message')

    function say(text, isError) {
      message.textContent = text
      message.classList.toggle('error', Boolean(isError))
    }

    async function connect(origin) {
      submit.disabled = true
      say('正在连接…')
      try {
        const health = await probe(origin)
        await remember(origin, health.version)
        say(`已连接 ThingPrism ${health.version}`)
        open(origin, false)
      } catch (error) {
        say(error.message, true)
        submit.disabled = false
      }
    }

    form.addEventListener('submit', (event) => {
      event.preventDefault()
      input.blur()
      const origin = normalize(input.value)
      if (!origin) say('请输入有效的地址', true)
      else void connect(origin)
    })

    function render(list) {
      const recent = document.getElementById('recent')
      const box = document.getElementById('servers')
      box.textContent = ''
      recent.classList.toggle('hidden', list.length === 0)
      for (const server of list) {
        const row = document.createElement('div')
        row.className = 'row'
        const pick = document.createElement('button')
        pick.type = 'button'
        pick.className = 'server'
        pick.textContent = server.origin.replace(/^https?:\/\//, '')
        if (server.version) {
          const small = document.createElement('small')
          small.textContent = `ThingPrism ${server.version}`
          pick.appendChild(small)
        }
        pick.addEventListener('click', () => {
          input.value = server.origin
          void connect(server.origin)
        })
        const remove = document.createElement('button')
        remove.type = 'button'
        remove.className = 'remove'
        remove.textContent = '移除'
        remove.addEventListener('click', async () => {
          const next = (await readServers()).filter((s) => s.origin !== server.origin)
          await writeServers(next)
          render(next)
        })
        row.append(pick, remove)
        box.appendChild(row)
      }
    }

    render(servers)
    if (servers[0]) input.value = servers[0].origin
  }

  async function errorPage() {
    const servers = await readServers()
    const last = servers[0]
    document.getElementById('server').textContent = last ? last.origin.replace(/^https?:\/\//, '') : ''
    document.getElementById('retry').addEventListener('click', () => {
      if (last) open(last.origin, true)
      else window.location.replace('index.html?switch=1')
    })
    document.getElementById('change').addEventListener('click', () => {
      window.location.href = 'index.html?switch=1'
    })
  }

  window.ThingPrismShell = { connectPage, errorPage, normalize }
})()
