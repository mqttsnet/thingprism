/** 「ch•••@example.com」: enough to recognise it, not enough to read over a shoulder. */
export function maskEmail(email: string): string {
  return email.replace(/^(.{1,2})[^@]*(@.*)$/, '$1•••$2')
}
