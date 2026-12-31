export const DEFAULT_TIMEZONE = 'Australia/Sydney'
export const DEFAULT_CALENDAR = { code: 'AU-NSW', name: 'New South Wales' }

// Join codes are 8 characters; show them as XXXX-XXXX so they're easy to read out.
export function formatJoinCode(code) {
  return code.length === 8 ? `${code.slice(0, 4)}-${code.slice(4)}` : code
}

export function normalizeJoinCode(input) {
  return input.replace(/[\s-]/g, '').toUpperCase()
}

export function isJoinCode(input) {
  return /^[A-Z2-9]{8}$/.test(normalizeJoinCode(input)) && !/[IO]/.test(normalizeJoinCode(input))
}

// The API replies with a plain message for expected problems; anything else gets a generic line.
export function errorMessage(data, fallback) {
  return typeof data?.detail === 'string' ? data.detail : fallback
}

export function timezoneOptions(supported = globalThis.Intl?.supportedValuesOf?.('timeZone')) {
  const zones = Array.isArray(supported) && supported.length ? supported : [DEFAULT_TIMEZONE]
  return zones.includes(DEFAULT_TIMEZONE) ? zones : [DEFAULT_TIMEZONE, ...zones]
}
