import { useEffect, useRef, useState } from 'react'
import { googleLoginUrl, useAccount } from './account.js'
import Home from './Home.jsx'
import Play from './Play.jsx'
import Practice from './Practice.jsx'
import Profile from './Profile.jsx'
import './App.css'

const pages = [
  { id: 'home', label: 'Home' },
  { id: 'practice', label: 'Practice' },
  { id: 'play', label: 'Play' },
  { id: 'leagues', label: 'Leagues', description: 'League play is coming soon.' },
  { id: 'profile', label: 'Profile' },
  { id: 'leaderboards', label: 'Leaderboards', description: 'League standings will appear here when league play launches.' },
]

function getCurrentPage() {
  const id = window.location.hash.slice(1)
  return pages.find((page) => page.id === id) ?? pages[0]
}

export default function App() {
  const [loginFailed] = useState(() => new URLSearchParams(window.location.search).get('auth_error') === 'google')
  const [page, setPage] = useState(() => loginFailed ? pages.find(({ id }) => id === 'profile') : getCurrentPage())
  const account = useAccount()
  const previousPage = useRef(page)
  const screens = useRef(null)
  const practicing = page.id === 'practice'

  useEffect(() => {
    if (loginFailed) {
      const url = new URL(window.location.href)
      url.searchParams.delete('auth_error')
      url.hash = 'profile'
      window.history.replaceState(window.history.state, '', url)
    }

    function handleHashChange() {
      setPage(getCurrentPage())
    }

    window.addEventListener('hashchange', handleHashChange)
    return () => window.removeEventListener('hashchange', handleHashChange)
  }, [loginFailed])

  useEffect(() => {
    if (previousPage.current === page) return
    previousPage.current = page
    const heading = page.id === 'practice' ? '.practice h1' : ':scope > main h1'
    screens.current.querySelector(heading)?.focus()
  }, [page])

  return (
    <>
      <header className="site-header">
        <nav className="site-nav" aria-label="Main navigation">
          {pages.map(({ id, label }) => (
            <a key={id} href={`#${id}`} aria-current={page.id === id ? 'page' : undefined}>
              {label}
            </a>
          ))}
          {account.status !== 'loading' && (
            <div className="account-nav">
              {account.user ? (
                <button type="button" className="account-action" onClick={account.signOut} disabled={account.signingOut}>
                  {account.signingOut ? 'Signing out…' : 'Sign out'}
                </button>
              ) : (
                <a className="account-action" href={account.googleEnabled ? googleLoginUrl : '#profile'}>Sign in</a>
              )}
            </div>
          )}
        </nav>
      </header>
      {account.signOutError && <p className="account-error" role="alert">{account.signOutError}</p>}

      <div ref={screens}>
        <div hidden={!practicing}>
          <Practice active={practicing} />
        </div>
        {page.id === 'home' && <Home />}
        {page.id === 'play' && <Play key={account.user?.id ?? 'guest'} account={account} />}
        {page.id === 'profile' && <Profile account={account} loginFailed={loginFailed} />}
        {page.description && (
          <main className="pending-page">
            <h1 tabIndex={-1}>{page.label}</h1>
            <p>{page.description}</p>
          </main>
        )}
      </div>
    </>
  )
}
