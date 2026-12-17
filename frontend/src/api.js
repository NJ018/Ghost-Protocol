// Every call to the Django API goes through this wrapper (docs/auth.md, "CSRF").
// - Sends the session cookie (same origin) and, on anything but GET, the X-CSRFToken header.
// - Turns error responses into an ApiError with Django's "detail" message.
// - On a 403 caused by an ended session, sends the user to the login page.

import { ApiError } from './apiError'
import * as sample from './sampleApi'

export { ApiError }

// VITE_SAMPLE_API=1 in frontend/.env.local answers the application calls below from
// sampleApi.js instead of Django, for building the screens before the step 8 API exists.
// Login, logout and health always use the real API.
export const usingSampleApi = import.meta.env.VITE_SAMPLE_API === '1'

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
    // Ops reviewers have their own login page.
    const loginPage = window.location.pathname.startsWith('/ops') ? '/ops/login' : '/login'
    if (
      response.status === 403 &&
      !path.startsWith('/auth/') &&
      window.location.pathname !== loginPage &&
      (await isLoggedOut())
    ) {
      window.location.assign(loginPage)
    }
    const problems = Array.isArray(data?.problems) ? data.problems : []
    throw new ApiError(response.status, errorMessage(data, response.status), problems)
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

// Logs a customer in with their phone number alone (no OTP). Returns the same as /auth/me.
export const phoneLogin = (phone) => api.post('/auth/phone-login', { phone })

// Ops reviewer login with username and password. Returns { id, role: 'ops_reviewer' | 'admin', username }.
// Throws ApiError 400 for a wrong username or password (also for an account that isn't a
// reviewer), 429 when locked out after 5 failed attempts.
export const opsLogin = (username, password) => api.post('/auth/login', { username, password })

// Ends the session. Returns { detail }.
export const logout = () => api.post('/auth/logout')

// Who is logged in: { id, role: 'customer' | 'ops_reviewer' | 'admin' | null, phone? , username? }.
// Throws ApiError 403 when nobody is.
export const getMe = () => api.get('/auth/me')

// --- Customer application (docs/design.md section 4, built in step 8) ---
//
// The shapes the screens rely on. Every call that changes an application returns it whole,
// so the screens never have to guess what changed.
//
// Application = {
//   id,                       UUID
//   status,                   'DRAFT' | 'DOCS_PENDING' | 'NEEDS_CUSTOMER_ACTION' | 'VERIFIED' | 'FLAGGED'
//                             | 'QUOTED' | 'IN_REVIEW' | 'ISSUED' | 'REJECTED' (design section 5)
//   flags,                    ops-review reason codes, e.g. ['NAME_MISMATCH']
//   customer: { name, phone, email, city, zone },     zone is 'A' or 'B'
//   invoice: Document | null,  the latest invoice upload
//   id_proof: Document | null, the latest ID upload
//   vehicle: { make, model, variant, fuel, engine_cc, ex_showroom_price, chassis_no,
//              engine_no, invoice_date, dealer_name } | null    null until confirmed without
//                                                               customer-fixable problems
//   idv: { standard, min, max } | null,   rupees, once the vehicle is confirmed (A6, A7)
//   preferences: { coverage_amount, budget_max, cover_level, usage, parking, flood_area,
//                  priorities, deductible, ask } | null          (design section 7)
//   submitted_quote: Quote | null,        the quote the customer submitted
//   policy_number: string | null,         once ISSUED
//   review_note: string | null,           the ops reviewer's note when they reject or ask for more
// }
//
// Document = {
//   id, doc_type: 'invoice' | 'id_proof',
//   status: 'extracted' | 'needs_reupload' | 'manual_entry',   manual_entry: the AI service was down
//   fields,        invoice: buyer_name, make, model, variant, fuel, engine_cc, ex_showroom_price,
//                  chassis_no, engine_no, invoice_date, dealer_name
//                  id_proof: full_name, date_of_birth, id_last4 (never more than 4 digits)
//   confidence,    { field: 0 to 1 }
//   problems: [Problem],
// }
//
// Problem = { code, message, fields: [field names], details: {}, customer_can_fix }
//   The as_dict() of backend/applications/rules.py.
//
// Quote = { id, plan_code: 'TPS' | 'CB' | 'CS' | 'CP' | 'MG' | 'TC' | 'CUSTOM', plan_name, config,
//           idv, breakdown, total }
//   breakdown is insurance_core.pricing.price(): { idv, idv_band, lines: [{ code, label, amount }],
//   net, gst, total, ... }

// Full state of one of the customer's own applications. Returns Application.
// Throws ApiError 404 for an application that doesn't exist or isn't theirs.
export const getApplication = (id) =>
  usingSampleApi ? sample.getApplication(id) : api.get(`/applications/${id}`)

// Screen 1. Body { name, email, city }; the phone comes from the login. Sets the zone from the
// city. Returns Application with status DOCS_PENDING. Throws ApiError 400 for a missing field.
export const createApplication = (details) =>
  usingSampleApi ? sample.createApplication(details) : api.post('/applications', details)

// Screens 2 and 3. type is 'invoice' or 'id_proof'. Sends multipart form data with the file
// in "file", and no Content-Type header so the browser adds the boundary.
// Returns { document: Document, application: Application }.
// If the AI service is down or fails, the document comes back with status 'manual_entry' and
// empty fields. Throws ApiError 400 for a file that isn't JPG, PNG or PDF, or is over 5 MB.
export function uploadDocument(id, type, file) {
  if (usingSampleApi) return sample.uploadDocument(id, type, file)
  const form = new FormData()
  form.append('file', file)
  return api.post(`/applications/${id}/documents?type=${encodeURIComponent(type)}`, form)
}

// Not a call: the address of the customer's own uploaded file, for a link or <img>.
// The session cookie authorises it.
export const documentFileUrl = (id, docId) =>
  usingSampleApi ? sample.documentFileUrl(id, docId) : `/api/applications/${id}/documents/${docId}/file`

// Screen 2. Body: the invoice fields the customer confirmed or corrected (the invoice fields of
// Document, with numbers as numbers and invoice_date as YYYY-MM-DD).
// Works after any invoice upload that isn't the wrong document, including manual entry.
// Runs the rules and returns { problems: [Problem], application: Application }.
// With a customer-fixable problem (CHASSIS_FORMAT, CHASSIS_MISMATCH) nothing is saved and
// application.vehicle stays as it was. Ops-review problems are saved in flags and don't block.
export const confirmVehicle = (id, fields) =>
  usingSampleApi ? sample.confirmVehicle(id, fields) : api.put(`/applications/${id}/vehicle`, fields)

// Screen 4. Body: the preference keys (design section 7). Unanswered keys are null.
// Returns Application. Throws ApiError 400 for a value the questions can't produce.
export const savePreferences = (id, keys) =>
  usingSampleApi ? sample.savePreferences(id, keys) : api.put(`/applications/${id}/preferences`, keys)

// Screen 5. Ranks the plans from the saved preferences. Returns insurance_core.recommend():
// { budget_applied, budget_max, plans: [RankedPlan], just_over_budget: RankedPlan | null,
//   no_plan_in_budget, cheapest_total, excluded: [{ code, reason }] }
// RankedPlan = { code, name, summary, tags, total, price (as Quote.breakdown), within_budget,
//                over_budget_by, over_budget_percent?, reasons: [{ code, points }], score }
export const getRecommendations = (id) =>
  usingSampleApi ? sample.getRecommendations(id) : api.post(`/applications/${id}/recommendations`)

// Screen 5. Body { plan_code } for a catalogue plan, or { plan_code: 'CUSTOM', cover_level,
// coverage_amount, addons, deductible } for "Build your own". Prices it with insurance_core and saves it.
// Returns Quote. Throws ApiError 400 for a coverage amount outside the band (the message gives
// the range) or an own-damage add-on on legal_minimum.
export const createQuote = (id, body) =>
  usingSampleApi ? sample.createQuote(id, body) : api.post(`/applications/${id}/quotes`, body)

// Screen 5. Body { quote_id }. Issues the policy (simulated) when there are no flags and the ID
// was read, otherwise sends the application to an ops reviewer. Returns Application, with
// status ISSUED and a policy_number, or IN_REVIEW.
export const submitApplication = (id, quoteId) =>
  usingSampleApi
    ? sample.submitApplication(id, quoteId)
    : api.post(`/applications/${id}/submit`, { quote_id: quoteId })

// --- Ops review (design section 9, built in step 11). Ops reviewers and admins only ---

// Applications waiting for a decision, the longest-waiting first. Returns
// [{ id, customer_name, car, reasons: [reason code], in_review_since, plan_name, total }].
export const getOpsQueue = () => api.get('/ops/queue')

// One application in review. Throws ApiError 404 for one that isn't in review (or doesn't exist).
// Returns {
//   id, status, flags, created_at, policy_number,
//   customer: { name, phone, email, city, zone },
//   review: { id, reasons, created_at } | null,
//   documents: { invoice: OpsDocument | null, id_proof: OpsDocument | null },
//   invoice_fields: [{ name, label, read, confidence, confirmed, changed_by_customer }],
//                     read: what the AI read; confirmed: what the customer confirmed
//   id_fields: { full_name, date_of_birth, id_last4, confidence },
//   checks: [{ check, value, against, result: 'pass' | 'flag' | 'not_checked', code, note, similarity? }],
//   quote: { id, plan_code, plan_name, idv, total, breakdown } | null,
// }
// OpsDocument = { id, status, file_type: 'jpg' | 'png' | 'pdf', created_at }
export const getOpsApplication = (id) => api.get(`/ops/applications/${id}`)

// Not a call: the address of an uploaded document for an <img>, <iframe> or link.
export const opsDocumentFileUrl = (id, docId) => `/api/ops/applications/${id}/documents/${docId}/file`

// decision is 'approve', 'reject' or 'ask_customer'. The note is shown to the customer and is
// required unless approving. Returns { status, policy_number, decision }.
// Throws ApiError 400 for a missing note, 404 once the application has left review.
export const decideApplication = (id, decision, note) =>
  api.post(`/ops/applications/${id}/decision`, { decision, note })
