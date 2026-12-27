/** The three forms of one invitation for a computer; the server writes them the same way. */
export const appLink = (server: string, code: string) => `thingprism://join?${new URLSearchParams({ server, code })}`
/** Between single quotes, which a link never contains. */
export const joinCommand = (link: string) => `thingprism runner --join '${link.replaceAll("'", '%27')}'`
/** 「tp.example.com:8443」, as people call a server; how it is reached is said separately. */
export const hostOf = (address: string) => address.replace(/^https?:\/\//, '')
/** Whether what somebody pasted can be such a link at all; the app on this computer looks closer. */
export const looksLikeLink = (text: string) => /^(https?:\/\/\S+\/connect#\S+|thingprism:\/\/join\?\S+)$/.test(text.trim())
