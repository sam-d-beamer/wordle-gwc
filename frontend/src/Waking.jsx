import { useEffect, useState } from 'react'
import { apiBaseUrl, googleLoginUrl } from './account.js'
import { isPlainClick, WAKE_NOTE_DELAY_MS, wakeApi } from './wake.js'

const WAKE_NOTE = 'Waking up the server. The first visit in a while can take up to a minute.'

// A loading message that explains a slow first load instead of leaving the player guessing.
export function Loading({ children }) {
  const [slow, setSlow] = useState(false)

  useEffect(() => {
    const timer = setTimeout(() => setSlow(true), WAKE_NOTE_DELAY_MS)
    return () => clearTimeout(timer)
  }, [])

  return <p role="status">{children}{slow && ` ${WAKE_NOTE}`}</p>
}

function readyRequest() {
  return fetch(`${apiBaseUrl}/ready`, { cache: 'no-store', signal: AbortSignal.timeout(30000) })
}

// Sign-in needs the API and the database. Waking them first means the player sees progress here rather than
// a blank page (or an error) while Google sign-in waits on a cold server.
export function SignInLink({ className, children, compact = false }) {
  const [state, setState] = useState('idle')

  async function handleClick(event) {
    if (!isPlainClick(event)) return
    event.preventDefault()
    if (state === 'waking') return
    setState('waking')
    if (await wakeApi(readyRequest)) {
      window.location.assign(googleLoginUrl)
    } else {
      setState('failed')
    }
  }

  let label = children
  if (state === 'waking') label = compact ? 'Waking…' : 'Waking up the server…'
  if (state === 'failed' && compact) label = 'Try again'

  return (
    <>
      <a className={className} href={googleLoginUrl} onClick={handleClick} aria-busy={state === 'waking' || undefined}>
        {label}
      </a>
      {!compact && state === 'waking' && (
        <p className="wake-note" role="status">The first sign-in in a while can take up to a minute.</p>
      )}
      {!compact && state === 'failed' && (
        <p className="wake-note" role="alert">The server is taking too long to wake up. Try again in a moment.</p>
      )}
    </>
  )
}
