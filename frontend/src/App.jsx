import { useEffect, useRef, useState } from 'react'
import Home from './Home.jsx'
import Practice from './Practice.jsx'
import './App.css'

const pages = [
  { id: 'home', label: 'Home' },
  { id: 'practice', label: 'Practice' },
  { id: 'leagues', label: 'Leagues', description: 'League play is coming soon.' },
  { id: 'profile', label: 'Profile', description: 'Player profiles will be available when accounts launch.' },
  { id: 'leaderboards', label: 'Leaderboards', description: 'League standings will appear here when league play launches.' },
]

function getCurrentPage() {
  const id = window.location.hash.slice(1)
  return pages.find((page) => page.id === id) ?? pages[0]
}

export default function App() {
  const [page, setPage] = useState(getCurrentPage)
  const previousPage = useRef(page)
  const screens = useRef(null)
  const practicing = page.id === 'practice'

  useEffect(() => {
    function handleHashChange() {
      setPage(getCurrentPage())
    }

    window.addEventListener('hashchange', handleHashChange)
    return () => window.removeEventListener('hashchange', handleHashChange)
  }, [])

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
        </nav>
      </header>

      <div ref={screens}>
        <div hidden={!practicing}>
          <Practice active={practicing} />
        </div>
        {page.id === 'home' && <Home />}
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
