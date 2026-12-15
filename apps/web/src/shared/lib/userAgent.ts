/** A short name for the browser and system in a User-Agent header, e.g. 「Chrome · macOS」. */
export function describeUserAgent(userAgent: string): string {
  const ua = userAgent.trim()
  if (!ua) return '未知设备'
  const browser = browserOf(ua)
  const system = systemOf(ua)
  if (!browser && !system) return ua.length > 40 ? `${ua.slice(0, 40)}…` : ua
  return [browser ?? '浏览器', system].filter(Boolean).join(' · ')
}

function browserOf(ua: string): string | null {
  // The ThingPrism mobile app (apps/mobile) appends this to its web view's user agent.
  if (/\bThingPrismApp\b/.test(ua)) return '手机 App'
  if (/MicroMessenger\//.test(ua)) return '微信'
  if (/Edg(e|A|iOS)?\//.test(ua)) return 'Edge'
  if (/(OPR|Opera)\//.test(ua)) return 'Opera'
  if (/(Firefox|FxiOS)\//.test(ua)) return 'Firefox'
  if (/(Chrome|CriOS|Chromium)\//.test(ua)) return 'Chrome'
  if (/Version\/[\d.]+.*Safari\//.test(ua)) return 'Safari'
  // The desktop app's web view on macOS and iOS: WebKit without the Safari token.
  if (/AppleWebKit\//.test(ua) && /(Macintosh|iPhone|iPad)/.test(ua)) return '桌面应用'
  return null
}

function systemOf(ua: string): string | null {
  if (/iPhone|iPad|iPod/.test(ua)) return 'iOS'
  if (/Android/.test(ua)) return 'Android'
  if (/Windows/.test(ua)) return 'Windows'
  if (/Macintosh|Mac OS X/.test(ua)) return 'macOS'
  if (/CrOS/.test(ua)) return 'ChromeOS'
  if (/Linux/.test(ua)) return 'Linux'
  return null
}
