/**
 * The mobile shell's own pages: pick the ThingPrism server to connect to (typed, pasted, a recent
 * one, or a pairing QR code), and what to do when it cannot be reached (Capacitor's
 * server.errorPath). Once connected, the app shows that server's phone app at <server>/m/, which
 * signs in with its own cookie as a browser does. No build step and no product logic here:
 * Capacitor injects its bridge as window.Capacitor and the native plugins are reached through
 * Capacitor.Plugins.
 *
 * Pairing links look like thingprism://pair?server=<address>&code=<code> (设置 → 个人 → 手机 App).
 * They arrive scanned with the camera button, pasted into the address field, from the system camera
 * when the app was closed (App.getLaunchUrl), or, while it runs, from the native side, which opens
 * this page with ?link=<the link> (MainActivity.java, SceneDelegate.swift).
 */
;(function () {
  const STORE_KEY = 'servers'
  const LOCAL_KEY = 'thingprism.servers'
  const HANDLED_KEY = 'thingprism.handledLink'
  const MAX_SERVERS = 5
  const PHONE_PATH = '/m/'
  const cap = window.Capacitor
  const plugins = (cap && cap.Plugins) || {}
  const native = Boolean(cap && cap.isNativePlatform && cap.isNativePlatform())

  async function readStore(key, localKey) {
    try {
      if (native && plugins.Preferences) return (await plugins.Preferences.get({ key })).value
      return window.localStorage.getItem(localKey)
    } catch {
      return null
    }
  }

  async function writeStore(key, localKey, value) {
    try {
      if (native && plugins.Preferences) await plugins.Preferences.set({ key, value })
      else window.localStorage.setItem(localKey, value)
    } catch {
      // Not remembered: asked again next time.
    }
  }

  /** Saved servers, most recently used first: [{ origin, version, usedAt }]. */
  async function readServers() {
    try {
      const list = JSON.parse((await readStore(STORE_KEY, LOCAL_KEY)) || '[]')
      return Array.isArray(list) ? list.filter((s) => s && typeof s.origin === 'string') : []
    } catch {
      return []
    }
  }

  function writeServers(list) {
    return writeStore(STORE_KEY, LOCAL_KEY, JSON.stringify(list.slice(0, MAX_SERVERS)))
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

  /** { origin, code } of a pairing link, or null when the text is not one. */
  function parseLink(text) {
    const value = String(text || '').trim()
    if (!/^thingprism:\/\/pair\b/i.test(value)) return null
    let url
    try {
      url = new URL(value)
    } catch {
      return null
    }
    const origin = normalize(url.searchParams.get('server'))
    const code = (url.searchParams.get('code') || '').trim()
    return origin && code ? { origin, code } : null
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
      throw new Error('连不上这个地址，请检查地址和网络（局域网地址要和电脑在同一个网络，或者用 Tailscale）')
    }
    if (status !== 200 || !data || typeof data.version !== 'string') {
      throw new Error('这个地址不是 ThingPrism 服务器')
    }
    return data
  }

  function go(target, replace) {
    if (replace) window.location.replace(target)
    else window.location.href = target
  }

  function open(origin, replace) {
    go(`${origin}${PHONE_PATH}`, replace)
  }

  async function remember(origin, version) {
    const servers = (await readServers()).filter((s) => s.origin !== origin)
    servers.unshift({ origin, version, usedAt: Date.now() })
    await writeServers(servers)
  }

  /** A pairing link seen before (the launch link is offered again whenever this page loads). */
  async function seen(link) {
    return (await readStore(HANDLED_KEY, HANDLED_KEY)) === link
  }

  async function connectPage() {
    const params = new URLSearchParams(window.location.search)
    const form = document.getElementById('connect')
    const input = document.getElementById('address')
    const submit = document.getElementById('submit')
    const message = document.getElementById('message')
    const scan = document.getElementById('scan')

    function say(text, isError) {
      message.textContent = text
      message.classList.toggle('error', Boolean(isError))
    }

    function busy(on) {
      submit.disabled = on
      scan.disabled = on
    }

    async function connect(origin) {
      busy(true)
      say('正在连接…')
      try {
        const health = await probe(origin)
        await remember(origin, health.version)
        say(`已连接 ThingPrism ${health.version}`)
        open(origin, false)
      } catch (error) {
        say(error.message, true)
        busy(false)
      }
    }

    /** Check the server of a pairing link, remember it, and sign in there with the code. */
    async function pair(link, raw) {
      busy(true)
      say('正在连接并登录…')
      await writeStore(HANDLED_KEY, HANDLED_KEY, raw)
      try {
        const health = await probe(link.origin)
        await remember(link.origin, health.version)
        go(`${link.origin}${PHONE_PATH}pair?code=${encodeURIComponent(link.code)}`, false)
        return true
      } catch (error) {
        input.value = link.origin
        say(error.message, true)
        busy(false)
        return false
      }
    }

    /** Text typed, pasted or scanned: a pairing link, or a server address. */
    function use(text) {
      const link = parseLink(text)
      if (link) return pair(link, String(text).trim())
      const origin = normalize(text)
      if (!origin) {
        say('请输入有效的地址或配对链接', true)
        return Promise.resolve(false)
      }
      return connect(origin)
    }

    form.addEventListener('submit', (event) => {
      event.preventDefault()
      input.blur()
      void use(input.value)
    })

    // ---------------------------------------------------------------- scanning

    if (native && plugins.CapacitorBarcodeScanner) {
      document.getElementById('scan-block').classList.remove('hidden')
      scan.addEventListener('click', async () => {
        let result
        try {
          result = await plugins.CapacitorBarcodeScanner.scanBarcode({
            hint: 0, // QR code
            scanInstructions: '扫描电脑上「手机 App」页的二维码',
            scanButton: false,
            scanText: ' ',
            cameraDirection: 1,
            scanOrientation: 3,
          })
        } catch (error) {
          const code = String((error && error.code) || '')
          if (code.endsWith('0006')) return // cancelled
          if (code.endsWith('0007')) say('没有相机权限：请在系统设置里允许 ThingPrism 使用相机', true)
          else say('没有扫到二维码，请重试', true)
          return
        }
        const text = (result && result.ScanResult) || ''
        if (!parseLink(text) && !normalize(text)) {
          say('这不是 ThingPrism 的配对二维码', true)
          return
        }
        await use(text)
      })
    }

    // ---------------------------------------------------------------- recent servers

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
        remove.setAttribute('aria-label', `移除 ${pick.textContent}`)
        remove.addEventListener('click', async () => {
          const next = (await readServers()).filter((s) => s.origin !== server.origin)
          await writeServers(next)
          render(next)
        })
        row.append(pick, remove)
        box.appendChild(row)
      }
    }

    const servers = await readServers()
    render(servers)

    // A pairing link first: from the native side (the app was running) or the one that started it.
    const passed = params.get('link')
    let launched = null
    if (!passed && native && plugins.App && plugins.App.getLaunchUrl) {
      try {
        launched = ((await plugins.App.getLaunchUrl()) || {}).url || null
      } catch {
        launched = null
      }
    }
    const incoming = passed || launched
    if (incoming && parseLink(incoming) && (passed || !(await seen(incoming)))) {
      if (await pair(parseLink(incoming), incoming)) return
    } else if (!params.has('switch') && !passed && servers[0]) {
      // Started normally: straight back to the last server. An unreachable one shows error.html.
      open(servers[0].origin, true)
      return
    }
    if (!input.value && servers[0]) input.value = servers[0].origin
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

  window.ThingPrismShell = { connectPage, errorPage, normalize, parseLink }
})()
