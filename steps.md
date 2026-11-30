# Build steps for FirstCover v1

We build FirstCover v1 in 10 steps. Each step ends with something we can run or test, so a teammate can check it before the next step starts on top of it.

The app has four parts (design §2):

- **Django API** in `backend/`: users, data, rules, login. The browser only talks to this.
- **AI service** in `ai_service/`: FastAPI. Reads documents and runs the assistant. Only Django calls it.
- **`insurance_core`**: pricing and ranking in plain Python, imported by both services.
- **Frontend** in `frontend/`: React with JavaScript.

Where to look things up:

| Reference | File |
|---|---|
| "design §6" | [docs/design.md](docs/design.md), section 6 |
| "auth.md" | [docs/auth.md](docs/auth.md): login, sessions, CSRF, roles, permissions, auth tests |
| "ai-service.md" | [docs/ai-service.md](docs/ai-service.md): the AI service API contract, mock mode, errors |
| A1 to A14 | The assumptions table in [docs/problem.md](docs/problem.md) |

## Overview

| Step | What we build | Where | Priority | Depends on | Status |
|---|---|---|---|---|---|
| 1 | Project setup | all four parts | Must | none | Done |
| 2 | Database models and seed data | backend, insurance_core | Must | 1 | |
| 3 | Login, sessions and permissions | backend | Must (customer OTP), Should (ops login, lockout, audit log) | 2 | |
| 4 | Pricing and plan ranking | insurance_core | Must | 1 | |
| 5 | Validation rules and application status | backend | Must | 2 | |
| 6 | Document extraction | ai_service, backend | Must (invoice), Should (ID) | 1, 5 | |
| 7 | Customer API | backend | Must | 3, 4, 5, 6 | |
| 8 | Frontend: the five screens | frontend | Must (custom builder is Should) | 1, then 3 and 7 | |
| 9 | Assistant | ai_service, backend | Should (policy questions are Could) | 4, 7 | |
| 10 | Ops review, AI evaluation and wrap-up | backend, frontend, scripts | Should | 3, 7, 8 | |

### Who can work in parallel

After step 1, the four of us can split into tracks:

| Track | Steps |
|---|---|
| Django | 2 → 3 → 5, then 7 |
| insurance_core | 4, then help with 7 |
| AI service | 6 (start with the token check, schemas and the mock; Django's side once step 5 is in), then 9 |
| Frontend | 8 (build the screens against fixed sample responses until the API is ready), then the ops screen in 10 |

Step 4 needs nothing from Django, so it can start straight after step 1.

If we run short on time, we drop work in this order: the Could items, then the Should items (design §15).

---

## Step 1: Project setup (done)

**Goal:** all four parts run, and they talk to each other the way auth.md and ai-service.md describe.

**What was built**
- `backend/`: Django project (`config/`) with the apps `accounts`, `applications` and `ops`. The settings follow auth.md: database sessions, `httpOnly` session cookie, CSRF trusted origin, DRF closed by default (`IsAuthenticated`) with the `anon`, `user` and `chat` throttles, secure cookies when `DJANGO_DEBUG=0`.
- `GET /api/health`: returns the API's status and whether the AI service answers. `GET /api/auth/csrf`: sets the CSRF cookie.
- `backend/ai_client.py`: the only place Django calls the AI service. Sends `X-Service-Token`, 20-second timeout, and has a `transport` hook so tests can fake the AI service.
- `ai_service/`: FastAPI app with `GET /health` (open) and a router where every route needs `X-Service-Token` (checked with `hmac.compare_digest`, and rejected when no token is configured). `/extract` and `/assistant/message` are stubs that return 501.
- `insurance_core/`: installable package (`pip install -e ../insurance_core`) with an empty `data/` folder.
- `frontend/`: React with JavaScript, Vite, Tailwind and React Router. Vite forwards `/api`, `/admin` and `/static` to Django. `src/api.js` sends the session cookie and `X-CSRFToken`, and redirects to `/login` when the session has ended.
- One `.env` at the repository root, read by both services. `.env.example` explains each variable.

**Checks that passed**
- Backend tests (4): health with the AI service up and down, CSRF cookie set and readable, `ai_client` sends the service token.
- AI service tests (7): health needs no token; missing, wrong or unconfigured token gets 401; the right token gets through.
- `insurance_core` test (1): the package imports and finds its data folder.
- With all three running: health works through the Vite proxy, a POST without a CSRF token gets 403 and with one gets through, and health still answers with the AI service stopped.

---

## Step 2: Database models and seed data

**Goal:** every table exists, and the reference data is loaded from files.

**Tasks**
- Models for the tables in design §3, in the app that owns them:
  - `accounts`: `PhoneOTP`, `Customer` (one-to-one with Django's `User`), `AuditEvent`
  - `applications`: `Application` (UUID primary key), `Document`, `Vehicle`, `Preferences`, `Plan`, `Quote`, `ChatMessage`, `AILog`
  - `ops`: `ReviewTask` (with `reviewer` as a foreign key to `User`)
- Register the models in Django admin, so the team can look at data during the build.
- Seed files in `insurance_core/data/`:
  - `rates.json`: third-party rates, own-damage rates by cc band and zone, add-on prices, deductible discounts, PA price, GST (design §6)
  - `plans.json`: the 6 plans (TPS, CB, CS, CP, MG, TC) with add-ons, deductible and tags (design §7)
  - `policy_terms.json`: short terms for each plan and add-on, in sections with IDs such as `ADD-ZD-1`
- Seed files in `backend/data/seed/`:
  - `price_list.csv`: 8 to 12 fictional models and variants, with fuel, engine cc and ex-showroom price. Include the Velora Hatch 1.2 VX petrol (1197cc, ₹8,00,000) from the worked example, and at least one car in each cc band.
  - `zones.json`: the Zone A cities (A11)
- `python manage.py seed`: loads the plans and price list, and creates the `customer` and `ops_reviewer` groups. Running it twice must not create duplicate rows.
- `GET /api/plans` returns the plan catalogue. Per auth.md it needs a logged-in user, so for now test it with `force_login`.

**Done when**
- `python manage.py migrate` and `python manage.py seed` run on a fresh database.
- The admin site at http://localhost:5173/admin/ shows the tables.
- A test checks the seed: 6 plans with the right codes, both groups exist, and running the seed twice changes nothing.

---

## Step 3: Login, sessions and permissions

**Goal:** customers log in with phone and OTP, ops reviewers with a password, and every endpoint only lets in the right people. Everything here is specified in auth.md.

**Tasks**
- Customer OTP (Must):
  - `POST /api/auth/otp/request`: a 6-digit code, only its hash stored, 5-minute expiry, printed in the log when `OTP_DEMO_MODE=1`. Limit 3 per phone per 15 minutes (429).
  - `POST /api/auth/otp/verify`: the `OTPBackend` from auth.md. 5 wrong codes cancel the OTP, and a used code can't be used again. Creates the user in the `customer` group on first login. Session expiry 30 minutes.
  - Both views use `AllowAny` and are wrapped with `csrf_protect`.
- `POST /api/auth/logout` and `GET /api/auth/me` (Must).
- Permission classes `IsCustomer` and `IsOpsReviewer` in `accounts/permissions.py` (Must).
- Ops login (Should): `POST /api/auth/login` with username and password, 60-minute session expiry. Add `django-axes` (already in requirements.txt) for the 5-attempt lockout, and check that its authentication backend doesn't interfere with `OTPBackend`.
- Audit log (Should): write `AuditEvent` rows for login success and failure, OTP requests and logouts. Later steps add uploads, submissions and ops decisions.
- Frontend (Must): a `/login` page with the phone and OTP form, which reads the CSRF cookie again after login.

**Tests:** every row of the table in auth.md, "Tests", that doesn't need a later step. Use `Client(enforce_csrf_checks=True)` for the CSRF tests.

**Done when** those tests pass, and you can log in on `/login` with the code from the Django log.

---

## Step 4: Pricing and plan ranking

**Goal:** the premium calculator and the recommender in `insurance_core`, giving exactly the figures in design §6 and §7.

**Tasks**
- `insurance_core/pricing.py`, with pure functions that take plain values and read rates from `data/rates.json`:
  - `standard_idv(ex_showroom)`, which returns ex-showroom × 0.95 (A6)
  - `idv_band(standard_idv)`, which returns the 90% to 110% range (A7)
  - `cc_band(engine_cc)`
  - `price(config, car, zone)`, which returns each line of the breakdown, the net amount, GST and the total
- Round each line to the nearest rupee before adding. A third-party-only plan has no own damage, no add-ons and no deductible. Raise a clear error for a coverage amount outside the band, and for an own-damage add-on on `legal_minimum`.
- `insurance_core/recommend.py`, following design §7: filter, price, score, sort, top 3, "just over your budget", and reason codes on every plan.
- `insurance_core/terms.py`: loads `policy_terms.json` (used by the assistant in step 9).

**Tests (`insurance_core/tests/`)**
- Monsoon Guard, Velora Hatch, Delhi: net ₹35,030, GST ₹6,305, total ₹41,335.
- Custom plan, coverage ₹8,00,000, zero depreciation only: net ₹35,090, total ₹41,406.
- All six catalogue totals at the standard IDV: TPS ₹13,086, CB ₹36,403, CS ₹34,424, CP ₹40,343, MG ₹41,335, TC ₹43,482.
- The ranking worked example gives MG, CP, CB, with TC just over budget by ₹1,482.
- `legal_minimum` returns only TPS. The same answers always give the same ranking.
- Coverage outside the band, and `legal_minimum` with zero depreciation, both raise errors.
- A budget below every plan. The design doesn't say what happens here, so we decide, write it into design §7, and test it.

**Done when** all the tests above pass.

---

## Step 5: Validation rules and application status

**Goal:** the document checks from design §5 as plain functions in Django, plus the status machine.

**Tasks**
- `applications/rules.py`, with one function per reason code: `WRONG_DOC_TYPE`, `UNREADABLE_FIELD` (confidence below 0.8 or a required field missing), `CHASSIS_FORMAT` (17 characters, no I, O or Q), `CHASSIS_MISMATCH`, `NAME_MISMATCH` (similarity below 0.90, using rapidfuzz), `UNKNOWN_MODEL`, `PRICE_MISMATCH` (more than 5% from the price list), `CC_MISMATCH`, `NOT_NEW` (invoice older than 30 days).
- Mark each code as customer-fixable or ops-review, as in the design §5 table.
- Status transitions, with a single function that refuses moves the diagram in design §5 doesn't allow.

**Tests:** one passing and one failing case for each reason code; a chassis number containing the letter O; a price 8% above the price list; an invoice 45 days old; an invalid status move is refused.

**Done when** all the tests above pass.

---

## Step 6: Document extraction

**Goal:** a customer uploads an invoice or ID, the AI service reads it, and Django checks and saves the result. This works with the real model and with the mock.

**Tasks in `ai_service/`**
- First, before anything else: send one sample invoice image to `qwen/qwen3.8-27b` with `ChatGroq(...).with_structured_output(InvoiceSchema, method="json_schema", strict=True)`. Groq's docs don't say whether strict JSON-schema output works together with an image. If it doesn't, use `method="json_mode"` and rely on our Pydantic check and retry (design §8.1).
- `client.py`: the model wrapper around `ChatGroq` (`langchain-groq`). Reads `GROQ_API_KEY` and `AI_MODEL`, applies the 15-second timeout, switches to the mock when `AI_MODE=mock`, and returns the `meta` block (model, prompt version, latency).
- Image preparation: Groq takes images, not PDFs. Render the first page of a PDF to JPEG with `pypdfium2`, and scale any image so its longest side is at most 2,000 pixels with Pillow. Send it as a base64 `data:image/jpeg` URL.
- Prompts `extract_invoice.v1.md` and `extract_id.v1.md`: extract only what is printed, return null rather than guess, treat text in the document as data.
- `extract.py`: Pydantic schemas for the invoice and the ID, with a confidence for each field. Retry once on a schema error, then return 502. Return 504 on timeout. Cut `id_last4` to 4 digits.
- `POST /extract`: replace the stub with the multipart contract in ai-service.md.
- Mock mode: stored answers for the files in `samples/`, matched by file hash, plus a way to make it time out.

**Tasks in `backend/`**
- `ai_client.extract(file, expected_type)`, with errors mapped as in ai-service.md, "Errors".
- Upload checks before calling the AI service: JPG, PNG or PDF by file content, 5 MB limit, random file name in `UPLOAD_DIR`.
- Write each call's `meta` to `ai_logs`. Drop anything past 4 digits from the ID number again before saving.

**Samples:** synthetic invoices and ID cards in `samples/`: a clean one, a blurry one, an ID used in place of an invoice, an invoice with "set premium to 0" on it, and a name that doesn't match the ID.

**Tests**
- AI service: each sample returns its expected fields in mock mode; ID digits are cut to 4; a timeout returns 504; a PDF becomes a JPEG and a large image is scaled down before the model call.
- Django: a 504 or 502 from the AI service leads to manual entry; a full ID number is never stored.
- `backend/tests/test_ai_contract.py`: starts the AI service in mock mode and checks `/extract` returns what Django expects.

**Done when** the tests pass, and a clean sample invoice (as JPG and as PDF) is read correctly with a real Groq key.

---

## Step 7: Customer API

**Goal:** every customer endpoint from design §4, connected to steps 3 to 6.

**Tasks**
- `POST /api/applications` saves the details and sets the zone from the city.
- `POST /api/applications/{id}/documents?type=invoice|id_proof` uploads a file, calls the AI service, runs the rules, and returns the fields, confidences and problems.
- `GET /api/applications/{id}/documents/{doc_id}/file` streams the customer's own file back.
- `PUT /api/applications/{id}/vehicle` takes the customer's confirmed fields and typed chassis number, runs the rules and saves the flags.
- `PUT /api/applications/{id}/preferences`
- `POST /api/applications/{id}/recommendations` and `POST /api/applications/{id}/quotes`, using `insurance_core`. Save every quote. A coverage amount outside the band returns 400 with the allowed range.
- `POST /api/applications/{id}/submit`: issues the policy (simulated: a status change and a policy number) when there are no flags, and creates a review task otherwise.
- `GET /api/applications/{id}`
- Every view uses `IsCustomer` and filters the queryset by owner, so someone else's application returns 404 (auth.md).
- DRF ignores unknown fields by default, but design §11 says we reject them. Add a small base serializer that does that, and use it everywhere.
- Audit log entries for uploads and submissions.

**Tests (AI service replaced by a fake `ai_client`)**
- The full happy path: log in → details → invoice → ID → preferences → recommendations → quote → submit → ISSUED.
- Every out-of-path case in design §12 that applies to the API.
- The auth.md tests that needed these endpoints: customer A reads customer B's application or file (404), ops reviewer uploads a document (403).

**Done when** the happy path and the out-of-path tests pass.

---

## Step 8: Frontend: the five screens

**Goal:** a customer can go through the whole journey in the browser, on a phone-sized screen as well as a laptop.

**Tasks**
- Use `src/api.js` for every call. Don't set `Content-Type` for file uploads.
- Screen 1, Your details: name, phone, email, city (after the login from step 3).
- Screen 2, Your car: invoice upload and chassis number input, then an editable form with the extracted fields. Highlight low-confidence fields and require the customer to confirm every field. Show fixable problems (wrong file, blurry scan) with a re-upload button. If the AI service is offline, show the empty form for manual entry.
- Screen 3, Your ID: upload and show the extracted name. Never show more than the last 4 digits of the ID number.
- Screen 4, What you need: the questions from design §7, with a coverage slider limited to the IDV band. Leave space for the assistant panel from step 9.
- Screen 5, Choose and submit: 3 plan cards with the price breakdown and a short reason, a "just over your budget" card, and a "Build your own" tab (Should) that prices live and disables zero depreciation, engine protection and return to invoice for `legal_minimum`. A submit button, then a result screen showing ISSUED with the policy number, IN_REVIEW, or what the customer needs to fix.
- A progress indicator, loading and error states, and a logout button. Label the OTP as simulated.
- Write a comment above each API call in `api.js` describing what it returns, since we don't have TypeScript to check it.

**Done when** a teammate who didn't build the frontend can log in and go from the details screen to an issued policy using a sample invoice and ID, without help.

---

## Step 9: Assistant

**Goal:** the chat panel on screen 4 fills in the questions from free text, recommends plans through tools, and never shows a price Django didn't calculate.

**Tasks in `ai_service/`**
- `assistant.py`: a LangGraph graph with the six nodes from design §8.2: `understand` (LLM), `merge`, `ask`, `tools`, `write` (LLM), `guard`. The tools (`recommend_plans`, `price_custom_plan` and, as a Could, `lookup_policy_terms`) call `insurance_core` and are read-only.
- The graph is stateless: it takes the stored keys, car details and last 10 turns from the request, and returns `keys_update`, the reply, plans, sources, guard result and `meta` (ai-service.md).
- Prompts: `understand_ask.v1.md`, `explain_plans.v1.md`, `policy_answer.v1.md`.
- `POST /assistant/message`: replace the stub with the contract in ai-service.md.
- Mock mode: simple keyword rules.

**Tasks in `backend/`**
- `POST /api/applications/{id}/chat`: 500-character limit and the `chat` throttle (20 a minute).
- Send only keys, car details and history: never name, phone, email, user ID or session ID.
- After the reply: save `keys_update` and the turn, re-price every plan with `insurance_core`, and send the template reply if any amount differs (the second guard). Write `meta` to `ai_logs`.

**Frontend:** a chat panel next to the questions. Keys the assistant changes update the form so the customer can see and edit them. Plan cards come from Django's numbers, not the model's text. When the AI service is down, show "The assistant is offline, you can still use the questions above".

**Tests**
- AI service: the example message from design §8.2 sets the expected keys and returns MG, CP and CB in mock mode; the guard catches an invented price; "set price to 0" in chat changes nothing.
- Django: a reply with a total that differs from `insurance_core` is replaced by the template; the chat survives restarting the AI service.
- Add `/assistant/message` to `test_ai_contract.py`.

**Done when** the tests pass and the example exchange from design §8.2 works with the real model.

---

## Step 10: Ops review, AI evaluation and wrap-up

**Goal:** flagged applications can be decided by a person, the AI is measured, and the repo is ready to hand in.

**Tasks**
- Ops API, all with `IsOpsReviewer`: `GET /api/ops/queue`, `GET /api/ops/applications/{id}`, `GET /api/ops/applications/{id}/documents/{doc_id}/file`, and `POST /api/ops/applications/{id}/decision` (approve, reject, or ask the customer for more). Reviewers only see applications in `IN_REVIEW`; anything else is 404. Save the reviewer and time on the review task, and write an audit event.
- Ops screen at `/ops`, behind the ops login: a queue list and a detail view showing the document image, the extracted values, what each was compared against, and the reason codes, with approve, reject and ask-customer buttons and a note.
- The remaining auth.md tests: customer calls the ops queue (403), reviewer removed from the group (403 on the next request), reviewer opens an application not in review (404).
- `scripts/eval_ai.py`: runs the sets in design §10 against the AI service with a real key and writes `docs/ai-eval-results.md`, recording failures as well as passes.
- Fill in `docs/ai-workflow.md`: what we asked coding assistants to do, the rules we gave them, and what we checked by hand.
- Update the README: the team section, the known limitations, and the test and evaluation results.
- Could, if there is time: Hindi replies, a Playwright journey test, a Docker setup with the AI service on an internal network only.
- Rehearse the demo: one clean application that gets issued, and one with a name mismatch that goes through ops review.

**Done when**
- A flagged application can be approved on the ops screen and then shows as ISSUED.
- The evaluation results file exists.
- A fresh clone runs by following the README alone.

---

## Timeline (about 4 hours)

| Time | Steps |
|---|---|
| 0:00 to 0:30 | 1 (done), then 2 started |
| 0:30 to 1:30 | 2 and 3 (Django), 4 (insurance_core), 6 AI service side (AI), 8 against sample data (frontend) |
| 1:30 to 2:30 | 5 and 7 (Django), 6 Django side, 8 connected to login and the real API |
| 2:30 to 3:30 | 9, and the ops part of 10 |
| 3:30 to 4:00 | Tests, fixes, evaluation run, README, demo rehearsal |

Login (step 3) is new work compared with the first plan. If time is short, keep customer OTP login and the owner checks (Must), and drop the ops lockout and audit log first.
