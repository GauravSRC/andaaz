import { createHash } from 'node:crypto'
import { expect, test } from '@playwright/test'

// The public client's PKCE protocol is exercised locally. No real account or token is used.
test('rejects an unsolicited callback, verifies PKCE and returns to the upload page', async ({ page, baseURL }) => {
  const login = 'https://login.andaaz.invalid'
  const api = 'https://api.andaaz.invalid/api'
  await page.route('**/api/config', route => route.fulfill({ json: {
    mode: 'cloud', clientId: 'mock-client', cognitoDomain: login, apiBase: api,
    redirectUri: baseURL + '/callback', logoutUri: baseURL + '/',
    maxBytes: 104857600, maxSeconds: 180,
  } }))
  let challenge = '', exchanges = 0
  await page.route(login + '/oauth2/authorize**', route => {
    const params = new URL(route.request().url()).searchParams
    expect(params.get('response_type')).toBe('code')
    expect(params.get('code_challenge_method')).toBe('S256')
    expect(params.has('client_secret')).toBe(false)
    challenge = params.get('code_challenge')!
    const callback = new URL(params.get('redirect_uri')!)
    callback.searchParams.set('state', params.get('state')!)
    callback.searchParams.set('code', 'mock-code')
    return route.fulfill({ status: 302, headers: { location: callback.href } })
  })
  await page.route(login + '/oauth2/token', route => {
    exchanges++
    const body = new URLSearchParams(route.request().postData()!)
    expect(body.get('grant_type')).toBe('authorization_code')
    expect(body.get('code')).toBe('mock-code')
    expect(createHash('sha256').update(body.get('code_verifier')!).digest('base64url')).toBe(challenge)
    return route.fulfill({
      headers: { 'access-control-allow-origin': '*' },
      json: { id_token: 'mock-session', expires_in: 900 },
    })
  })
  await page.route(api + '/jobs', async route => {
    expect(await route.request().headerValue('authorization')).toBe('Bearer mock-session')
    return route.fulfill({ status: 401, headers: { 'access-control-allow-origin': '*' }, json: {} })
  })
  await page.goto('/callback?state=invalid&code=wrong')
  await expect(page.getByText(/Sign-in failed or expired/)).toBeVisible()
  expect(exchanges).toBe(0)
  await page.getByRole('button', { name: 'Upload video' }).click()
  await expect(page).toHaveURL('/upload')
  await expect(page.getByText(/Gemini receives/)).toBeVisible()
  expect(exchanges).toBe(1)
  await page.locator('input[type=file]').setInputFiles({ name: 'broken.mp4', mimeType: 'video/mp4', buffer: Buffer.from('invalid') })
  await expect(page.getByRole('alert')).toContainText('Can’t preview')
  await page.getByRole('navigation').getByText('My recipes').click()
  await expect(page.getByText(/Session expired/)).toBeVisible()
  await expect(page.getByRole('button', { name: 'Sign out' })).toHaveCount(0)
})
