// The API normally keeps a replica running, but a release or platform restart can still leave it starting up for
// a while. These helpers wake it before a step that needs it and tell the player what's happening.

export const WAKE_NOTE_DELAY_MS = 4000
export const WAKE_TIMEOUT_MS = 90000
export const WAKE_RETRY_MS = 2000

const pause = (ms) => new Promise((resolve) => setTimeout(resolve, ms))

// Calls `request` (a GET of /ready) until it answers OK or the time runs out. Resolves true when ready.
export async function wakeApi(request, { timeoutMs = WAKE_TIMEOUT_MS, retryMs = WAKE_RETRY_MS, now = Date.now, sleep = pause } = {}) {
  const deadline = now() + timeoutMs
  for (;;) {
    try {
      const response = await request()
      if (response.ok) return true
    } catch {
      // Still starting up (or briefly unreachable): try again until the deadline.
    }
    if (now() + retryMs >= deadline) return false
    await sleep(retryMs)
  }
}

// A plain left click can be held while the server wakes; other clicks (new tab, etc.) go straight through.
export function isPlainClick(event) {
  return event.button === 0 && !event.metaKey && !event.ctrlKey && !event.shiftKey && !event.altKey
}
