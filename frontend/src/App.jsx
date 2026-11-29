import { useEffect, useRef, useState } from 'react'
import { googleLoginUrl, useAccount } from './account.js'
import Home from './Home.jsx'
import Leagues from './Leagues.jsx'
import Play from './Play.jsx'
import Practice from './Practice.jsx'
import Profile from './Profile.jsx'
import {
  PLAY_MODES,
  parseRoute,
  readNavCollapsed,
  readRememberedMode,
  rememberMode,
  rememberNavCollapsed,
} from './routes.js'
import './App.css'

const pages = [
  { id: 'home', label: 'Home' },
  { id: 'play', label: 'Play' },
  { id: 'profile', label: 'Profile' },
  { id: 'leaderboards', label: 'Leaderboards' },
]

const pendingScreens = {
  leaderboards: { label: 'Leaderboards', description: 'League standings will appear here when league play launches.' },
}

// Keeps the URL in step with the route and remembers the last Play mode.
function applyRoute(route) {
  if (route.page !== 'play') return
  rememberMode(route.mode)
  const hash = `#${route.canonicalHash}`
  if (window.location.hash !== hash) window.history.replaceState(window.history.state, '', hash)
}

function readRoute() {
  return parseRoute(window.location.hash, readRememberedMode())
}

export default function App() {
  const [loginFailed] = useState(() => new URLSearchParams(window.location.search).get('auth_error') === 'google')
  const [route, setRoute] = useState(() => (loginFailed ? parseRoute('#profile') : readRoute()))
  const [collapsed, setCollapsed] = useState(readNavCollapsed)
  const account = useAccount()
  const screens = useRef(null)
  const practicing = route.page === 'play' && route.mode === 'practice'
  const routeKey = `${route.page}/${route.mode ?? ''}`
  const previousRouteKey = useRef(routeKey)

  useEffect(() => {
    if (loginFailed) {
      const url = new URL(window.location.href)
      url.searchParams.delete('auth_error')
      url.hash = 'profile'
      window.history.replaceState(window.history.state, '', url)
    }
    applyRoute(readRoute())

    function handleHashChange() {
      const next = readRoute()
      applyRoute(next)
      setRoute(next)
    }

    window.addEventListener('hashchange', handleHashChange)
    return () => window.removeEventListener('hashchange', handleHashChange)
  }, [loginFailed])

  useEffect(() => {
    if (previousRouteKey.current === routeKey) return
    previousRouteKey.current = routeKey
    screens.current.querySelector('.practice-screen:not([hidden]) h1, :scope > main h1')?.focus()
  }, [routeKey])

  function toggleNavigation() {
    setCollapsed((current) => {
      rememberNavCollapsed(!current)
      return !current
    })
  }

  const playMode = PLAY_MODES.find(({ id }) => id === route.mode)
  const pending = route.page === 'leaderboards' ? pendingScreens.leaderboards : null
  const where = route.page === 'play'
    ? `Play · ${playMode.label}`
    : pages.find(({ id }) => id === route.page).label

  return (
    <>
      <header className="site-header">
        <div className="site-header-body" id="site-header-body" hidden={collapsed}>
          <nav className="site-nav" aria-label="Main navigation">
            {pages.map(({ id, label }) => (
              <a key={id} href={`#${id}`} aria-current={route.page === id ? 'page' : undefined}>
                {label}
              </a>
            ))}
            {account.status !== 'loading' && !account.user && (
              <div className="account-nav">
                <a className="account-action" href={account.googleEnabled ? googleLoginUrl : '#profile'}>Sign in</a>
              </div>
            )}
          </nav>
          {route.page === 'play' && (
            <nav className="mode-switch" aria-label="Play modes">
              {PLAY_MODES.map(({ id, label }) => (
                <a key={id} href={`#play/${id}`} aria-current={route.mode === id ? 'page' : undefined}>
                  {label}
                </a>
              ))}
            </nav>
          )}
        </div>
        <button
          type="button"
          className="nav-toggle"
          aria-expanded={!collapsed}
          aria-controls="site-header-body"
          onClick={toggleNavigation}
        >
          {collapsed && <span className="nav-toggle-label">{where}</span>}
          <svg className="nav-toggle-icon" viewBox="0 0 16 16" width="14" height="14" aria-hidden="true">
            <path d="M3 6l5 5 5-5" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" />
          </svg>
          <span className="sr-only">{collapsed ? 'Show navigation' : 'Hide navigation'}</span>
        </button>
      </header>

      <div ref={screens}>
        <div className="practice-screen" hidden={!practicing}>
          <Practice active={practicing} account={account} />
        </div>
        {route.page === 'home' && <Home />}
        {route.page === 'play' && (route.mode === 'solo' || route.mode === 'daily') && (
          <Play key={`${route.mode}/${account.user?.id ?? 'guest'}`} account={account} source={route.mode} />
        )}
        {route.page === 'play' && route.mode === 'leagues' && (
          <Leagues key={account.user?.id ?? 'guest'} account={account} />
        )}
        {route.page === 'profile' && <Profile account={account} loginFailed={loginFailed} />}
        {pending && (
          <main className="pending-page">
            <h1 tabIndex={-1}>{pending.label}</h1>
            <p>{pending.description}</p>
          </main>
        )}
      </div>
    </>
  )
}
