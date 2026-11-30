# AI service and the Django API

This file describes how the backend is split. Django (with Django REST Framework) is the API the browser talks to, and owns users, data, rules, pricing and ranking. A separate Python service (FastAPI) does the AI work: reading documents and running the assistant. Auth for both is in [auth.md](auth.md).

[design.md](design.md) describes the same split: section 2 (architecture), 3 (data model), 4 (API), 8 and 9 (AI pipelines and guardrails) and 11 (security) all assume it.

## Why two services

- Django gives us users, groups, permissions, session login, CSRF protection, the admin site and migrations without writing them ourselves. That covers most of the auth work in auth.md.
- The AI code (LangChain, LangGraph, Groq) is easier to run, test and restart on its own. If the model is slow or down, the Django API keeps working: customers can still type their details and get plans ranked from the form.
- The AI service can't touch the database, so a prompt injection can't change data even if it gets past the model.

The cost is one more process to run and one network call per AI request. For a hackathon demo that's two terminals instead of one.

## Layout

```mermaid
flowchart LR
    UI["React app"] -->|"session cookie + CSRF header, JSON"| DJ["Django API :8000"]
    DJ --> DB[("SQLite / PostgreSQL")]
    DJ --> FILES[("Uploads")]
    DJ -->|"X-Service-Token"| AIS["AI service :8001"]
    AIS --> LLM["Groq API or mock"]
    DJ -.->|"imports"| CORE["insurance_core package"]
    AIS -.->|"imports"| CORE
```

```
backend/                    Django project
  manage.py
  config/                   settings, urls, health endpoint
  accounts/                 OTP backend, session login and logout, roles, permissions, audit log
  applications/             models, views, rules, document upload, submit
  ops/                      review queue and decisions
  ai_client.py              the only place Django calls the AI service
  data/seed/                price_list.csv, zones.json (only Django uses these)
  tests/
ai_service/                 FastAPI app
  main.py                   routes, token check
  config.py                 settings from .env
  client.py                 model wrapper: timeout, mock switch, meta for ai_logs
  extract.py                invoice and ID extraction
  assistant.py              LangGraph assistant
  prompts/                  versioned prompt files
  tests/
insurance_core/             plain Python, no Django, no AI
  pyproject.toml            makes it installable with pip install -e
  pricing.py                premium calculator
  recommend.py              filter and score
  terms.py                  loads policy terms
  data/                     rates.json, plans.json, policy_terms.json
  tests/
```

`insurance_core` is a small package both services import. Pricing and ranking live there so the assistant's tools and the Django API use exactly the same code. It has no database access: it takes plain values and returns plain values.

## Who does what

| Job | Django API | AI service | insurance_core |
|---|---|---|---|
| Session login, CSRF, roles, permissions | Yes | | |
| Store applications, documents, quotes, chat history | Yes | | |
| Check file type and size on upload | Yes | | |
| Read invoice and ID images | | Yes | |
| Rules: name, chassis, price list, invoice date | Yes | | |
| Calculate premiums | Calls it | Calls it as a tool | Yes |
| Rank plans | Calls it | Calls it as a tool | Yes |
| Understand the customer's message, explain plans, answer cover questions | | Yes | |
| Check the assistant's reply (guard) | Yes, again | Yes | |
| Decide flagged applications | Ops reviewer through Django | | |

The guard runs twice on purpose. The AI service checks its own reply, then Django re-prices every plan code in the reply with `insurance_core` and drops the reply if any amount doesn't match. Django never shows a price it didn't calculate itself.

## The AI service is stateless

The AI service keeps nothing between requests. Django stores the chat history and preference keys, and sends the last 10 turns with each chat call. So the chat history survives a restart of either service.

## API contract

Base URL from `AI_SERVICE_URL`. Every request needs the `X-Service-Token` header. All responses are JSON.

### `GET /health`

Returns `{"ok": true, "mode": "live", "model": "qwen/qwen3.8-27b"}`. No token needed, so Docker and the README can check it.

### `POST /extract`

Multipart form:

| Field | Value |
|---|---|
| `file` | The image or single-page PDF, already checked by Django. Groq accepts images only, so the AI service turns a PDF into a JPEG of its first page, and scales large images down, before calling the model |
| `expected_type` | `invoice` or `id_proof` |

Response for an invoice:

```json
{
  "doc_type": "invoice",
  "fields": {
    "buyer_name": "Rahul Verma",
    "make": "Velora",
    "model": "Hatch",
    "variant": "1.2 VX",
    "fuel": "petrol",
    "engine_cc": 1197,
    "ex_showroom_price": 800000,
    "chassis_no": "MA3EWDE1S00123456",
    "engine_no": "K12NP123456",
    "invoice_date": "2026-11-20",
    "dealer_name": "Sunrise Motors"
  },
  "confidence": {
    "buyer_name": 0.97,
    "ex_showroom_price": 0.93,
    "chassis_no": 0.88
  },
  "meta": { "model": "qwen/qwen3.8-27b", "prompt_version": "extract_invoice.v1", "latency_ms": 2310, "attempts": 1 }
}
```

`confidence` has an entry for every field in `fields` (shortened here). A field the model couldn't read is `null` with confidence 0.

The model copies `engine_cc` and `ex_showroom_price` as printed ("Rs. 8,00,000.00") and the AI service converts them to whole numbers. Asked for a number directly, the model read ₹8,00,000.00 as 8000000 in our first live test. Dates come back as YYYY-MM-DD, and a value that isn't a clean number or date becomes `null` with confidence 0 rather than a guess.

For `id_proof`, `fields` holds `full_name`, `date_of_birth` and `id_last4`. The service cuts anything longer than 4 digits from `id_last4` before replying.

If the upload is a different document from the one expected, `doc_type` says what it looks like (for example `id_proof` when we asked for `invoice`) and Django raises `WRONG_DOC_TYPE`.

### `POST /assistant/message`

Request:

```json
{
  "application_id": "6f1c2a0e-...",
  "message": "our street floods in July, budget 42k, want zero dep",
  "keys": { "budget_max": null, "cover_level": "my_car_too", "priorities": [] },
  "car": { "model": "Velora Hatch 1.2 VX", "engine_cc": 1197, "ex_showroom_price": 800000, "zone": "A", "standard_idv": 760000 },
  "history": [
    { "role": "customer", "text": "hi" },
    { "role": "assistant", "text": "Hi, tell me what you need from your policy." }
  ]
}
```

No name, phone, email, ID details or session ID: the AI service refuses any field not shown here (422). `application_id` is only for matching log lines. `ex_showroom_price` is needed because the tools price plans with `insurance_core`.

Response:

```json
{
  "intent": "recommend",
  "keys_update": { "budget_max": 42000, "flood_area": "yes", "priorities": ["zero_dep"] },
  "reply": "I've set your budget to ₹42,000 ...",
  "plans": [
    { "code": "MG", "total": 41335, "reasons": ["MATCHED_PRIORITY:zero_dep", "FLOOD_AREA_ENGINE_COVER"], "just_over_budget": false, "over_budget_by": 0 },
    { "code": "TC", "total": 43482, "reasons": ["MATCHED_PRIORITY:zero_dep"], "just_over_budget": true, "over_budget_by": 1482 }
  ],
  "sources": [],
  "guard": { "passed": true, "fallback_used": false },
  "meta": { "model": "qwen/qwen3.8-27b", "prompt_version": "understand_ask.v1+explain_plans.v1", "latency_ms": 3120, "written_by": "model" }
}
```

Django then:
1. Saves `keys_update` to the application's preferences and shows the customer what changed.
2. Re-prices every plan in `plans` with `insurance_core` and replaces the totals with its own numbers. If any number differs, it logs the mismatch and shows its own template reply instead.
3. Saves the turn to the chat history and writes `meta` to `ai_logs`.

For a cover question, `plans` is empty and `sources` lists the policy term sections used, like `["ADD-EP-1"]`. For a custom plan, `plans` holds one entry with `"code": "CUSTOM"` and its `config`. `keys_update` holds only the keys this message changed. When a required key is missing, `intent` is still `recommend` (or `custom_plan`), `plans` is empty and the reply asks for it.

Only a failure to understand the message is an error (504 or 502). If writing the reply fails or runs out of time, the reply is a template built from the tool output (`"written_by": "template"`). Every model call stops at the 15-second deadline even if Groq's own timeout hasn't fired, because Groq's timeout applies to each network read, not the whole call.

Django's chat endpoint is `GET` and `POST /api/applications/{id}/chat`. POST answers `{offline, intent, reply, keys, changed_keys, plans, sources}`; each plan carries Django's own price breakdown and the `quote_id` it was saved under. If the AI service fails, POST answers 503 with `"offline": true` and the customer's message is kept.

### Errors

| Status | When | What Django does |
|---|---|---|
| 401 | Missing or wrong service token | Logs it as a configuration error |
| 422 | Bad request body, or a file that isn't a readable JPG, PNG or PDF of at most 5 MB | Bug on our side (Django checks the file first), logged |
| 502 | Model returned unusable output twice | Shows manual entry (extraction) or "assistant offline" (chat) |
| 504 | Model took longer than 15 seconds | Same as 502 |

Django calls the AI service with a 20-second timeout, a little longer than the service's own 15-second model timeout, so the service can return its 504 cleanly.

## Mock mode

With `AI_MODE=mock`, the AI service doesn't call Groq. `/extract` returns stored answers for the files in `samples/`, matched by file hash (`ai_service/mock/extract_answers.json`, written by `scripts/make_samples.py`), and `/assistant/message` uses simple keyword rules. Uploading `samples/mock_timeout.png` or `samples/mock_bad_output.png` makes `/extract` answer 504 or 502. Any other file reads as blank: every field `null`, so the customer types the details in. Django's test suite runs against mock mode, and its tests can also replace `ai_client.py` with a fake, so the Django tests don't need the AI service running at all.

## Running both locally

You need Python 3.11 or newer (we use 3.13) and Node 20 or newer. Both services read the one `.env` file at the repository root, so create it first:

```bash
cp .env.example .env    # then set DJANGO_SECRET_KEY and AI_SERVICE_TOKEN, see the comments in the file
```

Terminal 1, Django:

```bash
cd backend
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
pip install -e ../insurance_core
python manage.py migrate
python manage.py seed              # plans, price list, rate tables, groups
python manage.py createsuperuser
python manage.py runserver 8000
```

Terminal 2, AI service:

```bash
cd ai_service
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
pip install -e ../insurance_core
uvicorn main:app --host 127.0.0.1 --port 8001
```

Terminal 3, frontend: `cd frontend && npm install && npm run dev`.

Open http://localhost:5173. Vite forwards `/api` and `/admin` to Django on port 8000, so the browser sees a single origin and the session and CSRF cookies work without any CORS setup (see auth.md, "Same origin in development and in the demo").

`--host 127.0.0.1` keeps the AI service reachable only from this machine.

## Environment variables

| Name | Used by | Example |
|---|---|---|
| `DJANGO_SECRET_KEY` | Django | `change-me` |
| `DJANGO_DEBUG` | Django | `1` (local only) |
| `DATABASE_URL` | Django | `sqlite:///db.sqlite3` |
| `UPLOAD_DIR` | Django | `./uploads` |
| `FRONTEND_ORIGIN` | Django | `http://localhost:5173` |
| `OTP_DEMO_MODE` | Django | `1` |
| `AI_SERVICE_URL` | Django | `http://127.0.0.1:8001` |
| `AI_SERVICE_TOKEN` | Both | `long-random-string` |
| `GROQ_API_KEY` | AI service | `your-key-here` |
| `AI_MODE` | AI service | `live` or `mock` |
| `AI_MODEL` | AI service | `qwen/qwen3.8-27b` |
| `AI_OUTPUT_METHOD` | AI service | `json_schema` (strict) or `json_mode` |

## Tests

| Where | What |
|---|---|
| `insurance_core/tests` | Pricing and ranking worked examples from design.md sections 6 and 7 |
| `backend/tests` | Session and CSRF tests from auth.md, rules, upload, submit, ops decisions. AI service replaced by a fake client |
| `ai_service/tests` | Token check, schema of every response, ID digits cut to 4, guard catches an invented price, mock mode answers |
| `backend/tests/test_ai_contract.py` | Starts the AI service in mock mode and checks both endpoints return what Django expects |

## Decision

| Option | For | Against |
|---|---|---|
| Django only, AI code inside a Django app | One process, simpler to run | A slow or broken model call blocks Django workers. AI code can reach the database |
| Django + separate AI service (chosen) | Django keeps working if the model is down. AI can't touch data. Each side tested on its own | One more process and an internal API to keep in sync |
| FastAPI only, as in the first design | Least code | We'd write login, roles, admin and migrations ourselves |
