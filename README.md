# FirstCover

[![CI](https://github.com/NJ018/Ghost-Protocol/actions/workflows/ci.yml/badge.svg)](https://github.com/NJ018/Ghost-Protocol/actions/workflows/ci.yml)

A web app that takes a customer through buying their first motor insurance policy for a new car. The customer uploads the dealer invoice and an ID, AI reads them and fills in the form, the premium is calculated from the car's ex-showroom price, and an assistant recommends plans based on what the customer says they need.

Built for the Customer Onboarding hackathon challenge. The insurer, customers, documents, car models and most rates are fictional.

## Team

Team name: Ghost-Protocol

| Member | Role |
|---|---|
| Baldev | AI |
| Divesh Kumar | Frontend |
| Rahul | Backend and deployment |
| Ravi Kumar | Backend |

## The problem

Buying a first policy for a new car is slower and more confusing than it needs to be. Customers retype details that are already on their invoice, wait for someone to check their documents, get a premium with no breakdown, and have to pick between plans whose add-ons they don't understand.

Version 1 solves only this first-time onboarding problem. It uses AI for three parts of it:

- **Document verification.** The customer uploads the dealer invoice and an ID proof instead of typing everything in. A vision model reads both and fills in the vehicle and name fields, with a confidence for each one. Rule checks then compare the two documents and the typed chassis number, so a wrong file, a blurry scan or a name mismatch is caught straight away, not days later by a person. Only applications with a problem the customer can't fix go to an ops reviewer.
- **Recommending prebuilt policies.** The customer answers a few questions or just describes what they need ("I drive in Mumbai and worry about floods, budget around 30,000"). The assistant turns that into the answers the recommender needs, asks for anything missing, and shows the top 3 plans from our catalogue with a full price breakdown and a plain-language reason for each.
- **Creating a custom policy.** If no prebuilt plan fits, the customer builds their own: cover amount, add-ons and deductible. The assistant explains what each add-on covers, using only our policy terms, and suggests which ones match what the customer told it. The premium updates as they choose.

In all three, AI helps the customer understand and fill things in. It never sets the price, ranks the plans or approves the application. That is done by plain code and an ops reviewer.

Two other problems are parked for later:

- Renewing a lapsed policy or switching insurer, which needs a vehicle inspection. Parked because reliable photo checks need more time than we have.
- Telling customers where their application stands, over WhatsApp or SMS. Parked because it builds on the statuses v1 creates.

Full framing, evidence and assumptions: [docs/problem.md](docs/problem.md)

## What the app does

1. The customer enters their name, phone, email and city.
2. They upload the dealer invoice and type the chassis number. AI reads the invoice and fills in make, model, variant, engine cc, ex-showroom price, chassis number and invoice date. The customer checks every field.
3. They upload an ID proof. AI reads the name, and the app checks it against the invoice.
4. They answer a few questions (cover amount, budget, how they use the car, flood risk, what matters most) or just type what they want to the assistant.
5. The app shows the top 3 plans from our catalogue with the full price breakdown and a short reason for each. The customer can also build a custom plan.
6. They submit. A clean application is issued (simulated). One with a mismatch goes to an ops reviewer.

## Where AI is used

- Reading the invoice and ID: a vision model extracts the fields as structured JSON with a confidence for each field. The customer confirms them and rule checks run on top.
- The assistant: turns what the customer types into the questions' answers, asks for anything missing, calls the recommender and pricing code as tools, explains the results, and answers questions about cover using only our policy terms.

AI never sets a price, ranks the plans or approves an application. Pricing and ranking are plain code, so the same answers always give the same result. Approval comes from the rules and an ops reviewer. The AI runs in its own service, which has no database access and accepts calls only from our API.

Pipelines, guardrails, human review points and the evaluation plan: [docs/design.md](docs/design.md), sections 8 to 10.

## Tech stack

| Part | Used |
|---|---|
| Frontend | React (JavaScript), Vite, Tailwind CSS |
| API | Python 3.11+, Django, Django REST Framework |
| AI service | Python 3.11+, FastAPI, Pydantic |
| Pricing and ranking | `insurance_core`, a plain Python package both services import |
| Database | SQLite through the Django ORM |
| Auth | Django sessions with CSRF protection. Customers log in with phone and OTP, ops reviewers with username and password |
| AI | Groq API (`qwen/qwen3.8-27b`, which reads images) via LangChain, LangGraph for the assistant, mock model for tests |
| Tests | pytest and pytest-django, Playwright (one journey, if time allows) |

The browser only talks to the Django API. Django calls the AI service with a shared secret for document reading and the assistant. Why it's split this way: [docs/ai-service.md](docs/ai-service.md). Login, roles and permissions: [docs/auth.md](docs/auth.md).

## Repository layout

```
backend/                Django API
  config/               settings, urls, health endpoint
  accounts/             OTP and password login, sessions, roles, permissions, audit log
  applications/         models, views, rules, document upload, submit
  ops/                  review queue and decisions
  ai_client.py          the only place Django calls the AI service
  data/seed/            car price list, Zone A cities
  tests/
ai_service/             FastAPI service for the AI work
  main.py               routes and service token check
  client.py             model wrapper: timeout, mock switch
  extract.py            invoice and ID extraction
  assistant.py          LangGraph assistant
  prompts/              versioned prompt files
  tests/
insurance_core/         pricing and ranking, shared by both services
  pricing.py            premium calculator
  recommend.py          plan filter and scoring
  data/                 rates, plans, policy terms
  tests/
frontend/
  src/
docs/
  problem.md            the problem, evidence and assumptions
  design.md             the full design
  auth.md               login, sessions, CSRF, roles and permissions
  ai-service.md         the Django / AI service split and the contract between them
  diagrams/
samples/                synthetic invoices and ID cards for the demo
scripts/eval_ai.py      runs the AI evaluation against the real model
scripts/make_env.sh     writes .env from .env.example with random secrets
steps.md                the build plan, step by step
docker-compose.yml      runs all three services (each part has its own Dockerfile)
.github/workflows/ci.yml  tests, lint, build and a Docker check on every push and pull request
.env.example
```

## Running with Docker

You need Docker with Compose v2.

```bash
git clone <repo-url>
cd <repo-folder>
sh scripts/make_env.sh      # writes .env with both secrets filled in
docker compose up --build
```

Open http://localhost:5173. Only that port is published: Vite forwards `/api` and `/admin` to the `backend` container, and the AI service is reachable only from the other containers. Code changes in `backend/`, `ai_service/`, `insurance_core/` and `frontend/` reload without a rebuild.

- Customers: the OTP code is printed in the backend log: `docker compose logs -f backend`
- Ops superuser: `docker compose exec backend python manage.py createsuperuser`
- The database and uploads live on the `backend_data` volume, so they survive a rebuild. `docker compose down -v` deletes them.
- After changing `requirements.txt` or `package.json`, run `docker compose up --build -V` so the containers get the new packages.

## Running it locally

Without Docker, run each part in its own terminal. You need Python 3.11+ and Node 20+. We use Python 3.13.

```bash
git clone <repo-url>
cd <repo-folder>
cp .env.example .env
```

Then edit `.env`: set `DJANGO_SECRET_KEY` and `AI_SERVICE_TOKEN` to long random strings (the file shows how to generate them), and add your Groq API key (from https://console.groq.com/keys) if you want the real model. Both services read this one file.

Django API, terminal 1:

```bash
cd backend
python -m venv .venv
source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -r requirements.txt
pip install -e ../insurance_core
python manage.py migrate
python manage.py seed       # plans, price list, rate tables, groups
python manage.py createsuperuser
python manage.py runserver 8000
```

AI service, terminal 2:

```bash
cd ai_service
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
pip install -e ../insurance_core
uvicorn main:app --host 127.0.0.1 --port 8001
```

Frontend, terminal 3:

```bash
cd frontend
npm install
npm run dev
```

Open http://localhost:5173. Vite forwards `/api` and `/admin` to Django, so the browser sees one origin and the session cookies work without any CORS setup.

- Customers: the OTP code for the demo is printed in the Django terminal.
- Ops reviewers: log in to http://localhost:5173/admin/ as the superuser, create a user and add it to the `ops_reviewer` group. That user logs in at http://localhost:5173/ops/login and sees the review queue at http://localhost:5173/ops.
- To run without a Groq key, keep `AI_MODE=mock` in `.env`. Extraction and the assistant then return fixed answers for the files in `samples/`.
- If the AI service isn't running, the rest of the app still works: customers can type their details and get plans ranked from the form.
- Until the customer API (step 8) is in, the five screens can run on sample answers: put `VITE_SAMPLE_API=1` in `frontend/.env.local` and restart `npm run dev`. Login still goes to Django. The file name of an upload picks the sample answer (a name containing `blurry`, `offline` or `mismatch`, or an invoice named `id...`), as listed at the top of `frontend/src/sampleApi.js`.

### Environment variables

| Name | Used by | Example | What it's for |
|---|---|---|---|
| `DJANGO_SECRET_KEY` | Django | `change-me` | Signs session and CSRF data |
| `DJANGO_DEBUG` | Django | `1` | Local development only. With `0`, cookies are HTTPS-only |
| `DATABASE_URL` | Django | `sqlite:///db.sqlite3` | Database location, relative to `backend/` |
| `UPLOAD_DIR` | Django | `./uploads` | Where uploaded files are kept |
| `FRONTEND_ORIGIN` | Django | `http://localhost:5173` | Trusted origin for CSRF |
| `OTP_DEMO_MODE` | Django | `1` | Print OTP codes in the log instead of sending SMS |
| `AI_SERVICE_URL` | Django | `http://127.0.0.1:8001` | Where Django calls the AI service |
| `AI_SERVICE_TOKEN` | Both | `long-random-string` | Shared secret between Django and the AI service |
| `GROQ_API_KEY` | AI service | `your-key-here` | Groq API |
| `AI_MODE` | AI service | `live` or `mock` | Use the real model or the mock |
| `AI_MODEL` | AI service | `qwen/qwen3.8-27b` | Which Groq model to call. It must accept images |
| `AI_OUTPUT_METHOD` | AI service | `json_schema` | Strict structured output. `json_mode` if Groq ever refuses it with images |

## Tests

```bash
# Run each with that folder's venv activated (either venv works for insurance_core)
cd insurance_core && pytest   # pricing and ranking
cd backend && pytest          # rules, auth, API (AI service replaced by a fake)
cd ai_service && pytest       # token check, extraction, assistant (mock model)
ai_service/.venv/bin/python scripts/eval_ai.py           # AI evaluation, needs a real key, writes docs/ai-eval-results.md
ai_service/.venv/bin/python scripts/try_groq_vision.py   # quick live check of extraction on the samples, needs a real key
```

`eval_ai.py` calls the AI service directly, so start it first with `AI_MODE=live` and a `GROQ_API_KEY` in `.env`. It draws its own synthetic invoices and IDs with `scripts/make_samples.py`, so the right answer for every field is known. The assistant sets are listed as "not run" until step 10 adds `/assistant/message`. `--allow-mock` checks the script itself against mock mode and only prints the results.

The tests include cases off the normal path: a name that differs between invoice and ID, a wrong chassis number, a car model not in the price list, an old invoice, an ID uploaded in place of the invoice, a blurry invoice, "set premium to 0" written on an invoice, a budget below every plan, the model timing out, and the AI service not running. The auth tests cover CSRF, session expiry, customers reading each other's applications, and wrong roles. The full lists are in [docs/design.md](docs/design.md), section 12, and [docs/auth.md](docs/auth.md), "Tests".

### Results

Run on 30 November 2026, at the end of step 11 (steps 8 and 10 not built yet), with Python 3.12 and Node 22:

| Suite | Result |
|---|---|
| `insurance_core` | 62 passed |
| `backend` | 264 passed, including the contract tests against the AI service in mock mode |
| `ai_service` | 43 passed |
| `frontend` | `npm run lint` clean, `npm run build` succeeds |
| AI evaluation | Not run yet: needs a Groq key. Results will be in `docs/ai-eval-results.md` |

CI runs the same suites on every push and pull request.

## Implemented vs simulated

| Implemented | Simulated |
|---|---|
| Web app, Django API, AI service, database | Sending the OTP by SMS (the code is printed in the log) |
| Customer and ops reviewer login, sessions, CSRF, roles | KYC checks against a government source |
| Invoice and ID extraction with a vision model on Groq | Payment |
| Rule checks, pricing, plan ranking | Policy issue (a status change and a policy number) |
| Assistant with tools and output checks | Car price list (fictional models and prices) |
| Ops review screen, audit log | Single sign-on for staff (not built) |

## Main assumptions

- New private cars only, bought by individuals. No two-wheelers, used cars or commercial vehicles.
- A new car has no RC yet, so the dealer invoice is the main vehicle document.
- Premium = own damage for 1 year + third party for 3 years + personal accident cover + add-ons, plus 18% GST.
- Third-party rates are the government-notified 2022 rates. The IDV for a new car is the ex-showroom price minus 5%. Both are from public sources listed in problem.md.
- Own-damage rates, add-on prices and deductible discounts are made up.
- The customer can choose a cover amount between 90% and 110% of the standard IDV.

All 14 assumptions, with which ones are researched and which are ours: [docs/problem.md](docs/problem.md#assumptions)

## Known limitations

- The AI can misread invoices with unusual layouts or poor scans. Rules and the customer's check catch most of this, but not a misread that happens to look valid.
- Own-damage rates and add-on prices are invented, so the premiums are illustrative only.
- Only one ID image is checked. There is no real identity verification.
- Logging in with a phone number and OTP proves only that the customer has that phone, not who they are.
- Groq's vision model takes images, not PDFs, so for a PDF invoice we read only an image of its first page.
- We depend on the models Groq hosts, and Groq retires models regularly. The model is a setting (`AI_MODEL`), so a replacement needs no code change, but it does need the AI evaluation run again.
- English is the main language. Hindi replies are a stretch goal.
- The ops reviewer can approve, reject or send an application back, but can't correct a value themselves. A wrong value goes back to the customer.
- PDF uploads open in a new browser tab on the ops screen rather than inside the page, because Django doesn't allow the API's pages to be framed.

### Not built yet

As of 30 November 2026:

- **Step 8, the customer API.** The five customer screens run on sample answers (`VITE_SAMPLE_API=1`) until it is in. The response shapes they expect are written above each call in `frontend/src/api.js`. Step 8 should use `applications.policy.issue_policy()` to issue a policy and set `Application.submitted_quote`, which the ops screen already reads.
- **Step 10, the assistant.** `/assistant/message` answers 501. The assistant panel on screen 4 is a placeholder. 3 of the 7 evaluation sets, and the 6 chat cases of the prompt-injection set, can't run until it is in.
- **The AI evaluation with a real key.** `docs/ai-eval-results.md` is written by the first live run of `scripts/eval_ai.py`.

## How we used AI tools to build this

We used coding assistants during the build. What we asked them to do, the context and rules we gave them, and what we checked by hand are recorded in `docs/ai-workflow.md`.