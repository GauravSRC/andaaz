import { allowedPath } from './model'

interface Limits { maxBytes: number; maxSeconds: number }
type Cloud = Limits & {
  mode: 'cloud'
  clientId: string
  cognitoDomain: string
  redirectUri: string
  logoutUri: string
  apiBase: string
}
type Config = Cloud | (Limits & { mode: 'local' | 'demo'; apiBase: string })

export let config: Config
const sessionKey = 'andaaz.session'
const requestKey = 'andaaz.login'

export async function bootstrap() {
  const dev = import.meta.env.DEV && ['127.0.0.1', 'localhost'].includes(location.hostname)
  const r = await fetch(dev ? '/api/config' : '/runtime-config.json', { cache: 'no-store' })
  if (!r.ok) throw Error()
  const data = await r.json()
  if (!data.maxBytes || !data.maxSeconds) throw Error()
  if (dev && ['demo', 'local'].includes(data.mode)) {
    config = { ...data, apiBase: '/api' }
  } else {
    if (data.mode !== 'cloud' || !data.clientId || new URL(data.apiBase).protocol !== 'https:' ||
      new URL(data.cognitoDomain).protocol !== 'https:' || data.redirectUri !== location.origin + '/callback' ||
      data.logoutUri !== location.origin + '/') throw Error()
    config = data
    if (location.pathname === '/callback') return receiveCode(data)
  }
}

function base64url(data: Uint8Array) {
  return btoa(String.fromCharCode(...data)).replaceAll('+', '-').replaceAll('/', '_').replace(/=+$/, '')
}

export function sessionMillis() {
  const value = sessionStorage.getItem(sessionKey)
  if (!value) return 0
  try {
    const { mode, until, token } = JSON.parse(value)
    if (mode === config.mode && token && Number.isFinite(until)) return Math.max(0, until - Date.now())
  } catch { sessionStorage.removeItem(sessionKey) }
  return 0
}

export function authenticated() {
  return sessionMillis() > 0
}

export async function signIn(path: string) {
  if (config.mode !== 'cloud') {
    sessionStorage.setItem(sessionKey, JSON.stringify({
      mode: config.mode, token: 'local', until: Date.now() + 86400000,
    }))
    return
  }
  const state = base64url(crypto.getRandomValues(new Uint8Array(32)))
  const verifier = base64url(crypto.getRandomValues(new Uint8Array(64)))
  const hash = await crypto.subtle.digest('SHA-256', new TextEncoder().encode(verifier))
  sessionStorage.setItem(requestKey, JSON.stringify({ state, verifier, path, created: Date.now() }))
  const query = new URLSearchParams({
    state, client_id: config.clientId, redirect_uri: config.redirectUri, response_type: 'code',
    scope: 'openid', code_challenge_method: 'S256', code_challenge: base64url(new Uint8Array(hash)),
  })
  location.assign(config.cognitoDomain + '/oauth2/authorize?' + query)
}

async function receiveCode(c: Cloud) {
  const params = new URLSearchParams(location.search)
  history.replaceState(null, '', '/')
  const request = JSON.parse(sessionStorage.getItem(requestKey) || '{}')
  sessionStorage.removeItem(requestKey)
  const code = params.get('code')
  const message = 'Sign-in failed or expired. Please try again.'
  if (!code || !request.state || request.state !== params.get('state') ||
      Date.now() - request.created > 600000) return message
  const response = await fetch(c.cognitoDomain + '/oauth2/token', {
    method: 'POST',
    body: new URLSearchParams({
      grant_type: 'authorization_code', client_id: c.clientId, redirect_uri: c.redirectUri,
      code_verifier: request.verifier, code,
    }),
  })
  if (!response.ok) return message
  const { id_token, expires_in } = await response.json()
  if (!id_token || !Number.isFinite(expires_in)) return message
  // The API verifies signature and claims on every protected request.
  sessionStorage.setItem(sessionKey, JSON.stringify({
    mode: c.mode, token: id_token, until: Date.now() + (expires_in - 20) * 1000,
  }))
  if (allowedPath(request.path)) history.replaceState(null, '', request.path)
}

export function signOut() {
  sessionStorage.removeItem(sessionKey)
  if (config.mode === 'cloud') {
    const query = new URLSearchParams({ client_id: config.clientId, logout_uri: config.logoutUri })
    location.replace(config.cognitoDomain + '/logout?' + query)
  } else location.replace('/')
}

export class ApiError extends Error {
  constructor(message: string, readonly status: number) { super(message) }
}

export async function api<T>(path: string, method = 'GET', payload?: unknown): Promise<T> {
  const headers = new Headers()
  if (path !== '/sample') {
    if (!authenticated()) return expireSession()
    headers.set('Authorization', 'Bearer ' + JSON.parse(sessionStorage.getItem(sessionKey)!).token)
  }
  if (payload !== undefined) headers.set('Content-Type', 'application/json')
  const response = await fetch(config.apiBase + path, {
    method, headers, body: JSON.stringify(payload), cache: 'no-store', signal: AbortSignal.timeout(32000),
  }).catch(() => { throw Error('Could not reach Andaaz. Check your connection and retry.') })
  if (response.status === 401) return expireSession()
  if (response.status === 204) return undefined as T
  const data = await response.json().catch(() => null)
  if (!response.ok || !data) {
    throw new ApiError(typeof data?.detail === 'string' ? data.detail :
      'The server couldn’t complete this request. Please retry.', response.status)
  }
  return data
}

function expireSession(): never {
  sessionStorage.removeItem(sessionKey)
  window.dispatchEvent(new Event('expired'))
  throw new ApiError('Your session expired. Sign in again.', 401)
}
