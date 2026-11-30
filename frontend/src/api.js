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

async function request(path, init = {}) {
  const method = (init.method ?? 'GET').toUpperCase()
  const headers = new Headers(init.headers)
  if (method !== 'GET') headers.set('X-CSRFToken', csrfToken())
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
    const detail = data?.detail
    const message = typeof detail === 'string' ? detail : `Request failed (${response.status})`
    throw new ApiError(response.status, message)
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
