// Environment self-check: what a site could learn about the browser it is opened in.
// selfcheck({stun: 'host:port', probes: ['http://127.0.0.1:8736/', …]}) resolves to
// {candidates, probes: {url: 'reached' | 'blocked'}, timezone, language, webdriver, permissions}.

async function webrtcCandidates(stun) {
  const pc = new RTCPeerConnection({ iceServers: [{ urls: `stun:${stun}` }] })
  const found = []
  pc.onicecandidate = (event) => {
    if (event.candidate && event.candidate.candidate) found.push(event.candidate.candidate)
  }
  pc.createDataChannel('selfcheck')
  await pc.setLocalDescription(await pc.createOffer())
  await new Promise((resolve) => {
    const timer = setTimeout(resolve, 5000)
    pc.onicegatheringstatechange = () => {
      if (pc.iceGatheringState === 'complete') {
        clearTimeout(timer)
        resolve()
      }
    }
  })
  pc.close()
  return found
}

async function reach(url) {
  try {
    await fetch(url, { mode: 'no-cors', cache: 'no-store' })
    return 'reached'
  } catch {
    return 'blocked'
  }
}

async function permissionStates() {
  const states = {}
  for (const name of ['geolocation', 'notifications', 'camera', 'microphone', 'local-network-access']) {
    try {
      states[name] = (await navigator.permissions.query({ name })).state
    } catch {
      states[name] = 'unknown'
    }
  }
  states.locate = await new Promise((resolve) => {
    const timer = setTimeout(() => resolve('no answer'), 5000)
    navigator.geolocation.getCurrentPosition(
      () => {
        clearTimeout(timer)
        resolve('granted')
      },
      () => {
        clearTimeout(timer)
        resolve('denied')
      },
    )
  })
  return states
}

window.selfcheck = async ({ stun, probes }) => {
  const reached = {}
  for (const url of probes) reached[url] = await reach(url)
  return {
    candidates: await webrtcCandidates(stun),
    probes: reached,
    timezone: Intl.DateTimeFormat().resolvedOptions().timeZone,
    language: navigator.language,
    webdriver: navigator.webdriver,
    permissions: await permissionStates(),
  }
}
