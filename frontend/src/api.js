// Every call to the Django API goes through this wrapper (docs/auth.md, "CSRF").
// - Sends the session cookie (same origin) and, on anything but GET, the X-CSRFToken header.
// - Turns error responses into an ApiError with Django's "detail" message.
// - On a 403 caused by an ended session, sends the user to the login page.

export class ApiError extends Error {
  constructor(status, message) {
    super(message)
    this.status = status
  }
}

// Read the cookie on every call: Django changes the token at login.
function csrfToken() {
  return (
    document.cookie
      .split('; ')
      .find((c) => c.startsWith('csrftoken='))
      ?.split('=')[1] ?? ''
  )
}

// With session auth, Django answers "not logged in" with 403, the same status as
// "wrong role" or "CSRF failed". /api/auth/me tells them apart.
async function isLoggedOut() {
  const me = await fetch('/api/auth/me', { credentials: 'same-origin' })
  return me.status === 403
}

// DRF sends { detail: "..." }, or for invalid fields { field: ["message", ...] }.
function errorMessage(data, status) {
  if (typeof data?.detail === 'string') return data.detail
  const firstField = data && typeof data === 'object' ? Object.values(data)[0] : null
  if (Array.isArray(firstField) && typeof firstField[0] === 'string') return firstField[0]
  return `Request failed (${status})`
}

async function request(path, init = {}) {
  const method = (init.method ?? 'GET').toUpperCase()
  const headers = new Headers(init.headers)
  if (method !== 'GET') {
    // The app fetches the cookie on load, but a fast first POST could beat it.
    if (!csrfToken()) await fetch('/api/auth/csrf', { credentials: 'same-origin' })
    headers.set('X-CSRFToken', csrfToken())
  }
  // For FormData uploads, leave Content-Type to the browser (it adds the boundary).
  if (init.body && !(init.body instanceof FormData)) {
    headers.set('Content-Type', 'application/json')
  }

  const response = await fetch(`/api${path}`, { ...init, headers, credentials: 'same-origin' })
  const data = await response.json().catch(() => null)

  if (!response.ok) {
    if (
      response.status === 403 &&
      !path.startsWith('/auth/') &&
      window.location.pathname !== '/login' &&
      (await isLoggedOut())
    ) {
      window.location.assign('/login')
    }
    throw new ApiError(response.status, errorMessage(data, response.status))
  }
  return data
}

export const api = {
  get: (path) => request(path),
  post: (path, body) =>
    request(path, {
      method: 'POST',
      body: body instanceof FormData ? body : JSON.stringify(body ?? {}),
    }),
  put: (path, body) => request(path, { method: 'PUT', body: JSON.stringify(body) }),
}

// Sets the csrftoken cookie. Call once when the app loads, before any POST.
export const ensureCsrfCookie = () => api.get('/auth/csrf')

// Returns { status: 'ok', ai_service: { ok: boolean, mode: 'live' | 'mock' | null } }
export const getHealth = () => api.get('/health')

// --- Login (docs/auth.md, "Authentication") ---
// Django sends a new csrftoken cookie at login. csrfToken() reads the cookie on
// every call, so the next POST after login already uses the new token.

// Sends a login code (simulated: printed in the Django log).
// Returns { detail, expires_in } with expires_in in seconds.
// Throws ApiError 400 for an invalid number, 429 after 3 requests in 15 minutes.
export const requestOtp = (phone) => api.post('/auth/otp/request', { phone })

// Logs the customer in. Returns { id, role: 'customer', phone }.
// Throws ApiError 400 when the code is wrong, used or expired.
export const verifyOtp = (phone, code) => api.post('/auth/otp/verify', { phone, code })

// Ends the session. Returns { detail }.
export const logout = () => api.post('/auth/logout')

// Who is logged in: { id, role: 'customer' | 'ops_reviewer' | 'admin' | null, phone? , username? }.
// Throws ApiError 403 when nobody is.
export const getMe = () => api.get('/auth/me')
