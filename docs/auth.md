# Authentication and authorization

How users log in, what each role can do, and how the Django API and the AI service trust each other. The overall design is in [design.md](design.md), and the AI service contract is in [ai-service.md](ai-service.md).

## Where auth lives

All auth is handled by the Django API using Django's own session login. The AI service has no users, no login and no database. It only accepts calls from Django that carry a service token (see "Django to AI service" below).

```mermaid
flowchart LR
    C["Customer browser"] -->|"session cookie + CSRF header"| DJ["Django API"]
    O["Ops reviewer browser"] -->|"session cookie + CSRF header"| DJ
    A["Admin browser"] -->|"session cookie"| ADM["Django admin"]
    DJ -->|"X-Service-Token"| AIS["AI service (FastAPI)"]
    DJ --> DB[("Database, including sessions")]
    ADM --> DB
```

## Why sessions and not tokens

- Our only client is our own web app in the browser, served from the same site as the API. That is the case Django sessions are built for.
- The session ID sits in an `httpOnly` cookie, so JavaScript on the page can never read it. There is no token in memory or localStorage to steal.
- Sessions are stored on the server. Logging out, or an admin removing a user, ends the session immediately. With tokens we would need a blacklist and short lifetimes to get close to that.
- Django admin, DRF and the login helpers already use sessions, so there are fewer moving parts.

The cost is CSRF protection: because the browser sends the cookie automatically, every request that changes something must also send a CSRF token. That is covered below.

## Roles

We use Django's built-in `User` model with groups for roles.

| Role | Django group | Who | How they log in |
|---|---|---|---|
| Customer | `customer` | Someone applying for a policy | Phone number + OTP (simulated) |
| Ops reviewer | `ops_reviewer` | Staff who decide flagged applications | Username + password |
| Admin | superuser | The team, for setup and seed data | Django admin at `/admin/` |

A user belongs to exactly one of these. A customer account is created the first time a phone number verifies an OTP.

## Same origin in development and in the demo

Session cookies and CSRF are simplest when the browser sees one origin. In development, Vite forwards API calls to Django, so the browser only ever talks to `localhost:5173`:

```js
// frontend/vite.config.js
export default defineConfig({
  plugins: [react(), tailwindcss()],
  server: {
    port: 5173,
    proxy: {
      '/api': 'http://127.0.0.1:8000',
      '/admin': 'http://127.0.0.1:8000',
      '/static': 'http://127.0.0.1:8000',
    },
  },
})
```

For the final demo or a deployment, the built React app and Django sit behind one domain (for example nginx serving the build and passing `/api` and `/admin` to Django). Either way there are no cross-origin requests, so we don't need `django-cors-headers`.

## Authentication

### Endpoints

| Method and path | Auth needed | What it does |
|---|---|---|
| `GET /api/health` | No | API is up, and whether the AI service answers. Returns no user data |
| `GET /api/auth/csrf` | No | Sets the `csrftoken` cookie. The app calls this once when it loads |
| `POST /api/auth/otp/request` | No | Sends an OTP to a phone number (printed in the log in demo mode) |
| `POST /api/auth/otp/verify` | No | Checks the OTP and logs the customer in |
| `POST /api/auth/login` | No | Ops reviewer login with username and password |
| `POST /api/auth/logout` | Yes | Ends the session |
| `GET /api/auth/me` | Yes | Returns the user's ID and role, so the app knows what to show |

### Customers: phone and OTP

1. `POST /api/auth/otp/request` with `{ "phone": "9876543210" }`.
2. The server generates a 6-digit code, stores only its hash with a 5-minute expiry, and prints the code in the server log. Sending a real SMS is simulated.
3. `POST /api/auth/otp/verify` with the phone and code.
4. A custom authentication backend checks the code. If it's right, the view calls Django's `login()`, which creates a new session and sets the `sessionid` cookie.

The verify view calls `OTPBackend().authenticate(...)` directly rather than going through Django's `authenticate()`. django-axes (below) records every failed `authenticate()` call, and a failed OTP check has no username, so wrong codes would count against the whole IP address and could lock out every login from it. The OTP already has its own limit of 5 attempts.

Limits:
- 3 OTP requests per phone number per 15 minutes.
- 5 wrong codes and that OTP is cancelled. The customer has to request a new one.
- A used code can't be used again.

```python
# accounts/backends.py
class OTPBackend:
    def authenticate(self, request, phone=None, code=None):
        otp = PhoneOTP.objects.filter(phone=phone, used=False).order_by("-created_at").first()
        # verify() handles expiry and the attempt counter; mark_used() fails if
        # another request used the code first.
        if otp is None or not otp.verify(code) or not otp.mark_used():
            return None
        user = customer_user(phone)   # creates the user, the customer group membership and the Customer row
        return user if user.is_active else None

    def get_user(self, user_id):
        return User.objects.filter(pk=user_id).first()
```

```python
# settings.py
AUTHENTICATION_BACKENDS = [
    "axes.backends.AxesStandaloneBackend",          # refuses locked-out password logins
    "accounts.backends.OTPBackend",
    "django.contrib.auth.backends.ModelBackend",   # ops reviewers and admin
]
```

### Ops reviewers: username and password

`POST /api/auth/login` with username and password. The view calls `authenticate()` and then `login()`. Accounts are created by an admin. Passwords go through Django's standard password validators and are stored with Django's default hasher (PBKDF2).

Django has no built-in lockout, so we add `django-axes`: 5 failed logins in 15 minutes locks that username from that IP for 15 minutes. A locked-out login gets `429 {"detail": "Too many failed logins. Try again in 15 minutes."}`. The same lockout covers the Django admin login. Only accounts in `ops_reviewer` and superusers can log in here; anyone else gets the same "wrong username or password" answer.

### Sessions

| Setting | Value | Why |
|---|---|---|
| `SESSION_ENGINE` | `django.contrib.sessions.backends.db` | Sessions stored in the database, so logout and user removal take effect at once |
| `SESSION_COOKIE_HTTPONLY` | `True` | JavaScript can't read the session ID |
| `SESSION_COOKIE_SAMESITE` | `"Lax"` | Cookie isn't sent on cross-site form posts or background requests |
| `SESSION_COOKIE_SECURE` | `True` outside local development | Cookie only sent over HTTPS |
| `SESSION_SAVE_EVERY_REQUEST` | `True` | Each request pushes the expiry forward, so timeouts are based on inactivity |
| Customer timeout | 30 minutes of inactivity | Set at login with `request.session.set_expiry(1800)` |
| Ops reviewer timeout | 60 minutes of inactivity | `request.session.set_expiry(3600)` |

`login()` gives the user a new session ID, so a session ID planted before login (session fixation) is useless afterwards. `logout()` deletes the session row and clears the cookie.

### CSRF

Every `POST`, `PUT`, `PATCH` and `DELETE` must carry the CSRF token in an `X-CSRFToken` header.

- `GET /api/auth/csrf` is decorated with `ensure_csrf_cookie`, so the `csrftoken` cookie is set before the app sends anything.
- The `csrftoken` cookie is readable by JavaScript (`CSRF_COOKIE_HTTPONLY = False`, the default). That's expected: the token is only useful together with the session cookie, which JavaScript can't read.
- Django changes the CSRF token at login, so the app reads the cookie again after logging in rather than caching the old value.
- DRF's `SessionAuthentication` only enforces CSRF for users who are already logged in. The login, OTP request and OTP verify views are not logged in yet, so they use the `CsrfProtected` permission class (`accounts/permissions.py`), which runs DRF's own CSRF check. Django's `csrf_protect` decorator doesn't work on DRF function views (they are marked CSRF-exempt), and this way the error is the same JSON `"CSRF Failed: ..."` 403 as everywhere else.
- `CSRF_TRUSTED_ORIGINS = [FRONTEND_ORIGIN]`, so requests passed through the Vite proxy are accepted.

The frontend wrapper that every API call goes through (shortened from `frontend/src/api.js`):

```js
// frontend/src/api.js
function csrfToken() {
  return (
    document.cookie
      .split('; ')
      .find((c) => c.startsWith('csrftoken='))
      ?.split('=')[1] ?? ''
  )
}

async function request(path, init = {}) {
  const method = (init.method ?? 'GET').toUpperCase()
  const headers = new Headers(init.headers)
  if (method !== 'GET') headers.set('X-CSRFToken', csrfToken())

  const response = await fetch(`/api${path}`, { ...init, headers, credentials: 'same-origin' })
  const data = await response.json().catch(() => null)

  if (!response.ok) {
    // Not for the auth endpoints themselves, and not on the login page, to avoid a loop.
    if (response.status === 403 && !path.startsWith('/auth/') &&
        window.location.pathname !== '/login' && (await isLoggedOut())) {
      window.location.assign('/login')
    }
    throw new ApiError(response.status, data?.detail ?? `Request failed (${response.status})`)
  }
  return data
}

async function isLoggedOut() {
  const me = await fetch('/api/auth/me', { credentials: 'same-origin' })
  return me.status === 403
}
```

File uploads use the same wrapper with a `FormData` body. Don't set `Content-Type` yourself for those; the browser adds the multipart boundary.

## Authorization

### What each role can do

| Endpoint | Customer | Ops reviewer | Admin |
|---|---|---|---|
| `POST /api/applications` | Yes | No | No |
| `GET /api/applications/{id}` | Own only | No | No |
| `POST /api/applications/{id}/documents` | Own only | No | No |
| `GET /api/applications/{id}/documents/{doc_id}/file` | Own only | No | No |
| `PUT /api/applications/{id}/vehicle` | Own only | No | No |
| `PUT /api/applications/{id}/preferences` | Own only | No | No |
| `POST /api/applications/{id}/recommendations` | Own only | No | No |
| `POST /api/applications/{id}/quotes` | Own only | No | No |
| `POST /api/applications/{id}/chat` | Own only | No | No |
| `POST /api/applications/{id}/submit` | Own only | No | No |
| `GET /api/plans` | Yes | Yes | Yes |
| `GET /api/ops/queue` | No | Yes | Yes |
| `GET /api/ops/applications/{id}` | No | In review only | Yes |
| `GET /api/ops/applications/{id}/documents/{doc_id}/file` | No | In review only | Yes |
| `POST /api/ops/applications/{id}/decision` | No | In review only | Yes |
| `/admin/` | No | No | Yes |

"Own only" means the application belongs to the logged-in customer. Customer endpoints and ops endpoints are separate, so each view has one simple rule. Admins look at customer data through Django admin or the ops endpoints, not by acting as a customer.

### How it's enforced

Defaults for every DRF view in `settings.py`:

```python
REST_FRAMEWORK = {
    "DEFAULT_AUTHENTICATION_CLASSES": [
        "rest_framework.authentication.SessionAuthentication",
    ],
    "DEFAULT_PERMISSION_CLASSES": ["rest_framework.permissions.IsAuthenticated"],
    "DEFAULT_THROTTLE_CLASSES": [
        "rest_framework.throttling.AnonRateThrottle",
        "rest_framework.throttling.UserRateThrottle",
        "rest_framework.throttling.ScopedRateThrottle",
    ],
    "DEFAULT_THROTTLE_RATES": {
        "anon": "30/min",
        "user": "120/min",
        "chat": "20/min",
    },
}
```

A new endpoint is closed unless we open it on purpose. Only the health, CSRF, OTP and login endpoints use `AllowAny`. The OTP limit of 3 per 15 minutes is checked per phone number in the OTP view itself, because DRF's rate strings only take one unit of time (`/min`, `/hour`).

Permission classes in `accounts/permissions.py`:

```python
from rest_framework.permissions import BasePermission

class IsCustomer(BasePermission):
    def has_permission(self, request, view):
        return request.user.groups.filter(name="customer").exists()

class IsOpsReviewer(BasePermission):
    def has_permission(self, request, view):
        return request.user.is_superuser or request.user.groups.filter(name="ops_reviewer").exists()
```

Customers only ever see their own applications because the queryset is filtered by owner, not because we check after loading:

```python
class ApplicationViewSet(viewsets.ModelViewSet):
    permission_classes = [IsAuthenticated, IsCustomer]

    def get_queryset(self):
        return Application.objects.filter(customer__user=self.request.user)
```

Asking for someone else's application returns 404, not 403, so a customer can't find out which application IDs exist. Application IDs are UUIDs, not numbers counting up.

Ops reviewers see only applications with status `IN_REVIEW`. An ops decision is saved with the reviewer's user ID and time in `review_tasks`, and is also written to the audit log.

Group membership is read from the database on every request. Removing someone from `ops_reviewer` takes effect on their next request.

### Status codes

With session authentication, DRF answers "not logged in" with 403, not 401, because there is no `WWW-Authenticate` scheme for cookies. So:

| Situation | Status |
|---|---|
| No session, or session expired | 403, and `GET /api/auth/me` also returns 403 |
| Logged in but missing the CSRF header on a POST | 403 with "CSRF Failed" in the detail |
| Logged in but wrong role | 403 |
| Someone else's application | 404 |

The frontend wrapper above tells the first case apart from the others by calling `/api/auth/me`.

### Uploaded files

Files are stored outside Django's static and media URLs. They are only served through the two document endpoints above (customer and ops), which run the same permission checks as the rest of their views and stream the file back. There is no public URL for any upload.

## Django to AI service

The AI service is called only by Django, never by the browser. Browser sessions are not passed to it.

- The AI service listens on `127.0.0.1:8001` locally (an internal network in Docker), so it can't be reached from outside the machine.
- Every request from Django carries `X-Service-Token`, a random secret from `.env` (`AI_SERVICE_TOKEN`). The AI service rejects any request without the right token with 401, compared with `hmac.compare_digest`.
- Django sends only what each AI call needs: the document image, or the preference keys and car details. It never sends the customer's name, phone, email, user ID or session ID. The chat call carries the application UUID only so log lines can be matched up.
- The AI service never writes to the database. It returns results, and Django decides what to save.

## Audit log

An `audit_events` table records: login success and failure, OTP requests, logouts, document uploads, submissions, ops decisions and role changes. Each row has the user ID, action, application ID if any, IP address and time. It never stores OTP codes, passwords, session IDs or ID numbers.

## Other settings

| Setting | Value |
|---|---|
| `ALLOWED_HOSTS` | `localhost`, `127.0.0.1`, plus the demo domain |
| `CSRF_TRUSTED_ORIGINS` | `[FRONTEND_ORIGIN]` |
| `CSRF_COOKIE_SECURE` | `True` outside local development |
| `SECURE_SSL_REDIRECT` | `True` outside local development |
| `DEBUG` | Off unless `DJANGO_DEBUG=1` |
| `SECRET_KEY`, `AI_SERVICE_TOKEN` | From `.env`, never committed |

## Environment variables for auth

| Name | Example | Purpose |
|---|---|---|
| `DJANGO_SECRET_KEY` | `change-me` | Signs session and CSRF data |
| `DJANGO_DEBUG` | `1` | Local development only |
| `FRONTEND_ORIGIN` | `http://localhost:5173` | Added to `CSRF_TRUSTED_ORIGINS` |
| `AI_SERVICE_URL` | `http://127.0.0.1:8001` | Where Django calls the AI service |
| `AI_SERVICE_TOKEN` | `long-random-string` | Shared secret between Django and the AI service |
| `OTP_DEMO_MODE` | `1` | Print OTP codes in the log instead of sending SMS |

## Tests

| Test | Expected |
|---|---|
| No session on a protected endpoint | 403 |
| Logged in, POST without `X-CSRFToken` | 403, CSRF failed |
| OTP verify without a CSRF token | 403 (login views use `CsrfProtected`) |
| Session ID before login vs after login | Different (no session fixation) |
| Request after logout using the old `sessionid` cookie | 403 |
| No requests for 31 minutes as a customer | Next request 403 |
| Customer A reads customer B's application | 404 |
| Customer calls `/api/ops/queue` | 403 |
| Ops reviewer removed from `ops_reviewer`, then calls the queue | 403 on the next request |
| Ops reviewer uploads a document to an application | 403 |
| Ops reviewer opens an application not in review | 404 |
| Wrong OTP 5 times | OTP cancelled, the right code no longer works |
| 4th OTP request within 15 minutes | 429 |
| 6th wrong ops password within 15 minutes | Locked out by `django-axes` (429) |
| Call the AI service without `X-Service-Token`, or with the wrong one | 401 |
| Customer downloads another customer's document file | 404 |

In Django tests, `self.client.login(...)` or `force_login(user)` gives a logged-in session. Django's test client skips CSRF checks by default, so the CSRF tests create it with `Client(enforce_csrf_checks=True)`.

## What's simulated

- SMS delivery of OTP codes. The code is printed in the server log when `OTP_DEMO_MODE=1`.
- Real KYC. Logging in with a phone number proves nothing about identity, and we say so in the README.
- Single sign-on for staff. In a real insurer, ops reviewers would log in through the company's identity provider (for example with OpenID Connect) rather than Django passwords.
