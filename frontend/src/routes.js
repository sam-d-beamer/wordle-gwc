export const PLAY_MODES = [
  { id: 'practice', label: 'Practice' },
  { id: 'daily', label: 'Daily' },
  { id: 'solo', label: 'Solo' },
  { id: 'leagues', label: 'Leagues' },
]

export const PLAY_MODE_KEY = 'wordle-gwc:play-mode'
export const NAV_COLLAPSED_KEY = 'wordle-gwc:nav-collapsed'
const DEFAULT_MODE = 'practice'
const PAGES = ['home', 'play', 'profile', 'leaderboards']

const isMode = (value) => PLAY_MODES.some(({ id }) => id === value)

export function readNavCollapsed(storage = globalThis.localStorage) {
  try {
    return storage?.getItem(NAV_COLLAPSED_KEY) === '1'
  } catch {
    return false
  }
}

export function rememberNavCollapsed(collapsed, storage = globalThis.localStorage) {
  try {
    storage?.setItem(NAV_COLLAPSED_KEY, collapsed ? '1' : '0')
  } catch {
    // The navigation simply starts expanded next time.
  }
}

export function readRememberedMode(storage = globalThis.localStorage) {
  try {
    const mode = storage?.getItem(PLAY_MODE_KEY)
    return isMode(mode) ? mode : DEFAULT_MODE
  } catch {
    return DEFAULT_MODE
  }
}

export function rememberMode(mode, storage = globalThis.localStorage) {
  try {
    storage?.setItem(PLAY_MODE_KEY, mode)
  } catch {
    // Storage can be unavailable (private mode); the choice just isn't remembered.
  }
}

// Turns a URL hash into a page and, for Play, a mode. Plain "#play" opens the last-used mode,
// and the old "#practice" and "#leagues" links still work.
export function parseRoute(hash, rememberedMode = DEFAULT_MODE) {
  const [first, second] = hash.replace(/^#/, '').split('/')
  const fallbackMode = isMode(rememberedMode) ? rememberedMode : DEFAULT_MODE

  if (first === 'practice' || first === 'leagues') {
    return { page: 'play', mode: first, canonicalHash: `play/${first}` }
  }
  if (first === 'play') {
    const mode = isMode(second) ? second : fallbackMode
    return { page: 'play', mode, canonicalHash: `play/${mode}` }
  }
  const page = PAGES.includes(first) ? first : 'home'
  return { page, mode: null, canonicalHash: page }
}
