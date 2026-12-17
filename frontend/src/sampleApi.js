// A stand-in for the step 8 customer API, so the screens can be built and tried before it
// exists (steps.md, step 9). Turn it on with VITE_SAMPLE_API=1 in frontend/.env.local.
// It follows the shapes described in api.js and keeps the application in sessionStorage.
//
// The prices below come from a small copy of insurance_core's calculator and ranking, only
// for this sample mode. With the real API every price comes from Django (design section 6).
//
// Which answer an upload gets depends on the file name:
//   invoice slot  name starts with "id"        an ID card instead of an invoice (WRONG_DOC_TYPE)
//                 name contains "blurry"       price and chassis number unreadable
//                 name contains "offline"      the AI service is down: manual entry
//                 anything else                the clean Velora Hatch 1.2 VX invoice
//   ID slot       name contains "invoice"      an invoice instead of an ID (WRONG_DOC_TYPE)
//                 name contains "mismatch"     "Rahul Kumar Verma", which goes to ops review
//                 name contains "offline"      the AI service is down
//                 anything else                Rahul Verma's ID

import { ApiError } from './apiError'

const STORAGE_KEY = 'firstcover.sample.application'
const fileUrls = new Map() // document id -> object URL of the uploaded file (lost on reload)
let nextDocId = Date.now()

const wait = (ms = 350) => new Promise((resolve) => setTimeout(resolve, ms))

function load(id) {
  const app = JSON.parse(sessionStorage.getItem(STORAGE_KEY) ?? 'null')
  if (!app || app.id !== id) throw new ApiError(404, 'Not found.')
  return app
}

function save(app) {
  sessionStorage.setItem(STORAGE_KEY, JSON.stringify(app))
  return structuredClone(app)
}

function isoDaysAgo(days) {
  const d = new Date()
  d.setDate(d.getDate() - days)
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`
}

function problem(code, message, fields = [], details = {}) {
  const fixable = ['WRONG_DOC_TYPE', 'UNREADABLE_FIELD', 'CHASSIS_FORMAT', 'CHASSIS_MISMATCH']
  return { code, message, fields, details, customer_can_fix: fixable.includes(code) }
}

// --- Pricing and ranking: a copy of insurance_core for sample mode only -------------------

const RATES = {
  thirdParty: { upto_1000: 6521, '1001_1500': 10640, above_1500: 24596 },
  ownDamage: {
    upto_1000: { A: 0.024, B: 0.023 },
    '1001_1500': { A: 0.026, B: 0.025 },
    above_1500: { A: 0.028, B: 0.027 },
  },
  addons: {
    ZD: { name: 'Zero depreciation', rate: 0.004, needsOwnDamage: true },
    EP: { name: 'Engine protection', rate: 0.0015, needsOwnDamage: true },
    RTI: { name: 'Return to invoice', rate: 0.002, needsOwnDamage: true },
    RSA: { name: 'Roadside assistance', flat: 299, needsOwnDamage: false },
  },
  deductibleDiscount: { 0: 0, 2500: 0.05, 5000: 0.1 },
  paCover: 450,
  gst: 0.18,
}

const PLANS = [
  { code: 'TPS', name: 'Third-Party Shield', own_damage: false, addons: [], deductible: null, tags: ['legal_minimum', 'lowest_price'], summary: 'The cover the law requires: damage or injury you cause to other people, for 3 years, plus personal accident cover for you as the driver. Damage to your own car is not covered.' },
  { code: 'CB', name: 'Comprehensive Basic', own_damage: true, addons: [], deductible: 0, tags: ['own_damage'], summary: 'Covers your own car against accidents, theft, fire and floods for 1 year, plus 3 years of third-party cover and personal accident cover. No add-ons.' },
  { code: 'CS', name: 'City Saver', own_damage: true, addons: ['RSA'], deductible: 5000, tags: ['own_damage', 'roadside_help', 'deductible'], summary: 'Comprehensive cover with roadside assistance at a lower price, because you pay the first Rs 5,000 of each own-damage claim yourself.' },
  { code: 'CP', name: 'Comprehensive Plus', own_damage: true, addons: ['ZD', 'RSA'], deductible: 0, tags: ['own_damage', 'zero_dep', 'roadside_help'], summary: 'Comprehensive cover where replaced parts are paid in full with no deduction for wear, plus roadside assistance.' },
  { code: 'MG', name: 'Monsoon Guard', own_damage: true, addons: ['ZD', 'EP'], deductible: 0, tags: ['own_damage', 'zero_dep', 'engine_protection'], summary: 'Comprehensive cover for areas where roads flood: zero depreciation plus engine protection against water getting into the engine.' },
  { code: 'TC', name: 'Total Care', own_damage: true, addons: ['ZD', 'EP', 'RTI', 'RSA'], deductible: 0, tags: ['own_damage', 'zero_dep', 'engine_protection', 'invoice_value_back', 'roadside_help'], summary: 'Every add-on we offer: zero depreciation, engine protection, return to invoice if the car is stolen or written off, and roadside assistance.' },
]

const ccBand = (cc) => (cc <= 1000 ? 'upto_1000' : cc <= 1500 ? '1001_1500' : 'above_1500')
const standardIdv = (exShowroom) => Math.round(exShowroom * 0.95)
const idvBand = (std) => ({ min: Math.round(std * 0.9), max: Math.round(std * 1.1) })

function price(config, car, zone) {
  const std = standardIdv(car.ex_showroom_price)
  const band = idvBand(std)
  const idv = config.coverage_amount ?? std
  if (idv < band.min || idv > band.max) {
    throw new ApiError(400, `coverage_amount must be between ${band.min} and ${band.max}`)
  }
  const ownDamage = config.cover_level === 'my_car_too'
  const addons = [...new Set(config.addons ?? [])]
  const deductible = config.deductible ?? 0
  if (!ownDamage) {
    const needOd = addons.filter((code) => RATES.addons[code].needsOwnDamage)
    if (needOd.length) {
      throw new ApiError(400, `${needOd.join(', ')} need own-damage cover and can't be added to a third-party-only plan`)
    }
    if (deductible) throw new ApiError(400, 'A third-party-only plan has no deductible')
  }

  const bandCode = ccBand(car.engine_cc)
  const lines = []
  if (ownDamage) {
    const od = Math.round(idv * RATES.ownDamage[bandCode][zone])
    lines.push({ code: 'OWN_DAMAGE', label: 'Own damage, 1 year', amount: od })
    const discount = RATES.deductibleDiscount[deductible]
    if (discount) {
      lines.push({
        code: 'DEDUCTIBLE_DISCOUNT',
        label: `Discount for a Rs ${deductible.toLocaleString('en-IN')} deductible`,
        amount: -Math.round(od * discount),
      })
    }
  }
  lines.push({ code: 'THIRD_PARTY', label: 'Third party, 3 years', amount: RATES.thirdParty[bandCode] })
  lines.push({ code: 'PA_COVER', label: 'Personal accident cover', amount: RATES.paCover })
  for (const code of addons) {
    const addon = RATES.addons[code]
    lines.push({ code: `ADDON:${code}`, label: addon.name, amount: addon.flat ?? Math.round(idv * addon.rate) })
  }
  const net = lines.reduce((sum, line) => sum + line.amount, 0)
  const gst = Math.round(net * RATES.gst)
  return {
    cover_level: config.cover_level,
    zone,
    cc_band: bandCode,
    standard_idv: std,
    idv_band: band,
    idv,
    addons,
    deductible: ownDamage ? deductible : null,
    lines,
    net,
    gst,
    total: net + gst,
  }
}

function planConfig(plan, coverageAmount) {
  return {
    cover_level: plan.own_damage ? 'my_car_too' : 'legal_minimum',
    coverage_amount: coverageAmount,
    addons: plan.addons,
    deductible: plan.deductible ?? 0,
  }
}

function score(plan, keys) {
  const tags = new Set(plan.tags)
  const reasons = []
  for (const priority of keys.priorities ?? []) {
    if (tags.has(priority)) reasons.push({ code: `MATCHED_PRIORITY:${priority}`, points: 3 })
  }
  if (tags.has('engine_protection')) {
    if (keys.flood_area === 'yes') reasons.push({ code: 'FLOOD_AREA_ENGINE_COVER', points: 2 })
    else if (keys.flood_area === 'not_sure') reasons.push({ code: 'FLOOD_UNSURE_ENGINE_COVER', points: 1 })
  }
  if (tags.has('roadside_help')) {
    if (keys.usage === 'long_trips') reasons.push({ code: 'LONG_TRIPS_ROADSIDE', points: 2 })
    else if (keys.usage === 'daily_city') reasons.push({ code: 'DAILY_CITY_ROADSIDE', points: 1 })
  }
  if (tags.has('invoice_value_back') && keys.parking === 'street') {
    reasons.push({ code: 'STREET_PARKING_INVOICE_COVER', points: 1 })
  }
  return reasons
}

const byScoreThenPrice = (a, b) => b.score - a.score || a.total - b.total || a.code.localeCompare(b.code)
const byPrice = (a, b) => a.total - b.total || a.code.localeCompare(b.code)

function recommend(keys, car, zone) {
  const budget = keys.budget_max ?? null
  const excluded = []
  const kept = PLANS.filter((plan) => {
    const legalMinimum = keys.cover_level === 'legal_minimum'
    let reason = null
    if (legalMinimum && plan.own_damage) reason = 'CUSTOMER_WANTS_LEGAL_MINIMUM'
    else if (!legalMinimum && !plan.own_damage) reason = 'CUSTOMER_WANTS_OWN_DAMAGE'
    else if (keys.deductible != null && (plan.deductible ?? 0) > keys.deductible) reason = 'DEDUCTIBLE_TOO_HIGH'
    if (reason) excluded.push({ code: plan.code, reason })
    return !reason
  })

  const candidates = kept.map((plan) => {
    const quote = price(planConfig(plan, keys.coverage_amount), car, zone)
    return {
      code: plan.code,
      name: plan.name,
      summary: plan.summary,
      tags: plan.tags,
      total: quote.total,
      price: quote,
      within_budget: budget == null || quote.total <= budget,
      over_budget_by: budget == null ? 0 : Math.max(0, quote.total - budget),
      reasons: score(plan, keys),
    }
  })
  if ((keys.priorities ?? []).includes('lowest_price')) {
    candidates
      .filter((c) => c.within_budget)
      .sort(byPrice)
      .slice(0, 3)
      .forEach((c, i) => c.reasons.push({ code: `LOWEST_PRICE_RANK:${i + 1}`, points: 3 - i }))
  }
  for (const c of candidates) c.score = c.reasons.reduce((sum, r) => sum + r.points, 0)

  const within = candidates.filter((c) => c.within_budget).sort(byScoreThenPrice)
  let over = candidates.filter((c) => !c.within_budget).sort(byPrice)
  let justOver = null
  if (within.length && budget != null) {
    const close = over.filter((c) => c.score > within[0].score && c.total * 100 <= budget * 105)
    if (close.length) {
      justOver = close.sort(byScoreThenPrice)[0]
      over = over.filter((c) => c !== justOver)
    }
  }
  for (const c of within) c.reasons.push({ code: budget == null ? 'NO_BUDGET_GIVEN' : 'WITHIN_BUDGET', points: 0 })
  for (const c of over) c.reasons.push({ code: 'OVER_BUDGET', points: 0 })
  if (justOver) {
    justOver.reasons.push({ code: 'JUST_OVER_BUDGET', points: 0 })
    justOver.over_budget_percent = Math.round((justOver.over_budget_by * 1000) / budget) / 10
  }
  return {
    budget_applied: budget != null,
    budget_max: budget,
    plans: [...within, ...over].slice(0, 3),
    just_over_budget: justOver,
    no_plan_in_budget: candidates.length > 0 && within.length === 0,
    cheapest_total: candidates.length ? Math.min(...candidates.map((c) => c.total)) : null,
    excluded,
  }
}

// --- Rules: a copy of the checks in backend/applications/rules.py --------------------------

const ZONE_A = ['delhi', 'new delhi', 'mumbai', 'navi mumbai', 'kolkata', 'chennai', 'bengaluru', 'bangalore', 'hyderabad', 'pune', 'ahmedabad']

const PRICE_LIST = [
  ['Kestrel', 'Mini', '0.8 E', 'petrol', 796, 415000],
  ['Kestrel', 'Mini', '1.0 S', 'cng', 998, 560000],
  ['Velora', 'Hatch', '1.0 LX', 'petrol', 998, 620000],
  ['Velora', 'Hatch', '1.2 VX', 'petrol', 1197, 800000],
  ['Velora', 'Hatch', '1.2 ZX AMT', 'petrol', 1197, 875000],
  ['Nimbra', 'Urban', '1.2 S', 'petrol', 1199, 710000],
  ['Velora', 'Sedan', '1.5 VX', 'diesel', 1493, 1150000],
  ['Kestrel', 'Cross', '1.5 SX', 'petrol', 1462, 1240000],
  ['Arvon', 'Terra', '2.0 TD', 'diesel', 1956, 1890000],
  ['Arvon', 'Terra', '2.0 TD AT', 'diesel', 1956, 2075000],
].map(([make, model, variant, fuel, engine_cc, ex_showroom_price]) => ({ make, model, variant, fuel, engine_cc, ex_showroom_price }))

const norm = (value) => String(value ?? '').trim().replace(/\s+/g, ' ').toLowerCase()
const normChassis = (value) => String(value ?? '').replace(/[\s-]/g, '').toUpperCase()

function vehicleChecks(vehicle, typedChassis) {
  const problems = []
  const chassis = normChassis(typedChassis ?? vehicle.chassis_no)
  if (!/^[A-HJ-NPR-Z0-9]{17}$/.test(chassis)) {
    problems.push(problem('CHASSIS_FORMAT', "That chassis number doesn't look right: it must be 17 letters and digits, without I, O or Q.", ['chassis_no']))
  }
  if (typedChassis != null && chassis !== normChassis(vehicle.chassis_no)) {
    problems.push(problem('CHASSIS_MISMATCH', "The chassis number you typed doesn't match the one on the invoice. Please check both.", ['chassis_no']))
  }
  const entry = PRICE_LIST.find(
    (e) => norm(e.make) === norm(vehicle.make) && norm(e.model) === norm(vehicle.model) &&
      norm(e.variant) === norm(vehicle.variant) && (!vehicle.fuel || norm(e.fuel) === norm(vehicle.fuel)),
  )
  if (!entry) {
    problems.push(problem('UNKNOWN_MODEL', "We couldn't find this car in our price list. A reviewer will check it.", ['make', 'model', 'variant']))
  } else {
    if (Math.abs(vehicle.ex_showroom_price - entry.ex_showroom_price) * 100 > entry.ex_showroom_price * 5) {
      problems.push(problem('PRICE_MISMATCH', 'The ex-showroom price on the invoice is quite different from our price list. A reviewer will check it.', ['ex_showroom_price']))
    }
    if (vehicle.engine_cc !== entry.engine_cc) {
      problems.push(problem('CC_MISMATCH', "The engine size on the invoice doesn't match our price list. A reviewer will check it.", ['engine_cc']))
    }
  }
  const age = Math.round((new Date(isoDaysAgo(0)) - new Date(vehicle.invoice_date)) / 86400000)
  if (age > 30) problems.push(problem('NOT_NEW', `The invoice is ${age} days old. A reviewer will check it.`, ['invoice_date']))
  if (age < 0) problems.push(problem('FUTURE_INVOICE_DATE', 'The invoice date is in the future. A reviewer will check it.', ['invoice_date']))
  return problems
}

// --- Sample extraction answers ------------------------------------------------------------

const CLEAN_INVOICE = {
  buyer_name: 'Rahul Verma',
  make: 'Velora',
  model: 'Hatch',
  variant: '1.2 VX',
  fuel: 'petrol',
  engine_cc: 1197,
  ex_showroom_price: 800000,
  chassis_no: 'MA3EWDE1S00123456',
  engine_no: 'K12NP123456',
  invoice_date: isoDaysAgo(10),
  dealer_name: 'Sunrise Motors',
}

function confidences(fields, value = 0.95) {
  return Object.fromEntries(Object.entries(fields).map(([k, v]) => [k, v == null ? 0 : value]))
}

function readInvoice(fileName) {
  if (fileName.startsWith('id')) {
    return {
      status: 'needs_reupload', fields: {}, confidence: {},
      problems: [problem('WRONG_DOC_TYPE', 'This looks like id_proof, not invoice. Please upload the invoice.', [], { expected: 'invoice', received: 'id_proof' })],
    }
  }
  if (fileName.includes('offline')) return { status: 'manual_entry', fields: {}, confidence: {}, problems: [] }
  if (fileName.includes('blurry')) {
    const fields = { ...CLEAN_INVOICE, ex_showroom_price: null, chassis_no: 'MA3EWDE1S0O123456' }
    return {
      status: 'needs_reupload',
      fields,
      confidence: { ...confidences(fields, 0.9), chassis_no: 0.55 },
      problems: [problem('UNREADABLE_FIELD', "We couldn't read some details clearly. Please check them, type them in, or upload a clearer copy.", ['ex_showroom_price', 'chassis_no'])],
    }
  }
  return { status: 'extracted', fields: { ...CLEAN_INVOICE }, confidence: { ...confidences(CLEAN_INVOICE), chassis_no: 0.88 }, problems: [] }
}

function readId(fileName, invoiceName) {
  if (fileName.includes('invoice')) {
    return {
      status: 'needs_reupload', fields: {}, confidence: {},
      problems: [problem('WRONG_DOC_TYPE', 'This looks like invoice, not id_proof. Please upload the id_proof.', [], { expected: 'id_proof', received: 'invoice' })],
    }
  }
  if (fileName.includes('offline')) return { status: 'manual_entry', fields: {}, confidence: {}, problems: [] }
  const fields = {
    full_name: fileName.includes('mismatch') ? 'Rahul Kumar Verma' : 'Rahul Verma',
    date_of_birth: '1994-03-12',
    id_last4: '4821',
  }
  const problems = []
  if (invoiceName && norm(invoiceName) !== norm(fields.full_name)) {
    problems.push(problem('NAME_MISMATCH', "The name on the invoice and the name on the ID don't match closely enough. A reviewer will check this.", ['buyer_name', 'full_name'], { similarity: 0.79 }))
  }
  return { status: 'extracted', fields, confidence: confidences(fields, 0.96), problems }
}

function setFlags(app, codes, keep) {
  app.flags = [...new Set([...app.flags.filter(keep), ...codes])].sort()
}

// --- The calls, as described in api.js ------------------------------------------------------

export async function getApplication(id) {
  await wait(150)
  return structuredClone(load(id))
}

export async function createApplication({ name, email, city }) {
  await wait()
  if (!name?.trim()) throw new ApiError(400, 'name: This field may not be blank.')
  if (!city?.trim()) throw new ApiError(400, 'city: This field may not be blank.')
  return save({
    id: crypto.randomUUID(),
    status: 'DOCS_PENDING',
    flags: [],
    customer: { name: name.trim(), phone: null, email, city: city.trim(), zone: ZONE_A.includes(norm(city)) ? 'A' : 'B' },
    invoice: null,
    id_proof: null,
    vehicle: null,
    idv: null,
    preferences: null,
    submitted_quote: null,
    policy_number: null,
    review_note: null,
    quotes: [],
  })
}

export async function uploadDocument(id, type, file) {
  await wait(1200) // reading a document takes a moment
  const app = load(id)
  if (file.size > 5 * 1024 * 1024) throw new ApiError(400, 'The file is larger than 5 MB.')
  const name = file.name.toLowerCase()
  const read = type === 'invoice' ? readInvoice(name) : readId(name, app.invoice?.fields?.buyer_name)
  const document = { id: nextDocId++, doc_type: type, ...read }
  fileUrls.set(document.id, URL.createObjectURL(file))
  app[type] = document
  if (type === 'id_proof') setFlags(app, read.problems.filter((p) => !p.customer_can_fix).map((p) => p.code), (c) => c !== 'NAME_MISMATCH')
  if (read.problems.some((p) => p.customer_can_fix)) app.status = 'NEEDS_CUSTOMER_ACTION'
  else if (app.status === 'NEEDS_CUSTOMER_ACTION') app.status = 'DOCS_PENDING'
  return { document: structuredClone(document), application: save(app) }
}

export function documentFileUrl(_id, docId) {
  return fileUrls.get(docId) ?? null
}

export async function confirmVehicle(id, body) {
  await wait()
  const app = load(id)
  const { typed_chassis_no: typed, buyer_name, ...vehicle } = body
  const problems = vehicleChecks(vehicle, typed)
  if (problems.some((p) => p.customer_can_fix)) {
    return { problems, application: structuredClone(app) }
  }
  app.vehicle = { ...vehicle, chassis_no: normChassis(vehicle.chassis_no) }
  if (app.invoice) app.invoice.fields = { ...app.invoice.fields, buyer_name }
  const std = standardIdv(vehicle.ex_showroom_price)
  app.idv = { standard: std, ...idvBand(std) }
  setFlags(app, problems.map((p) => p.code), (c) => c === 'NAME_MISMATCH')
  app.status = app.flags.length ? 'FLAGGED' : 'VERIFIED'
  return { problems, application: save(app) }
}

export async function savePreferences(id, keys) {
  await wait()
  const app = load(id)
  if (!['legal_minimum', 'my_car_too'].includes(keys.cover_level)) {
    throw new ApiError(400, 'cover_level: This field is required.')
  }
  app.preferences = { ...keys }
  return save(app)
}

export async function getRecommendations(id) {
  await wait(500)
  const app = load(id)
  if (!app.vehicle || !app.preferences) throw new ApiError(400, 'Confirm the car and answer the questions first.')
  return recommend(app.preferences, app.vehicle, app.customer.zone)
}

export async function createQuote(id, body) {
  await wait(250)
  const app = load(id)
  if (!app.vehicle) throw new ApiError(400, 'Confirm the car first.')
  let config
  let plan = null
  if (body.plan_code && body.plan_code !== 'CUSTOM') {
    plan = PLANS.find((p) => p.code === body.plan_code)
    if (!plan) throw new ApiError(400, `Unknown plan ${body.plan_code}`)
    config = planConfig(plan, app.preferences?.coverage_amount ?? null)
  } else {
    const { cover_level, coverage_amount = null, addons = [], deductible = 0 } = body
    config = { cover_level, coverage_amount, addons, deductible }
  }
  const breakdown = price(config, app.vehicle, app.customer.zone)
  const quote = {
    id: app.quotes.length + 1,
    plan_code: plan?.code ?? 'CUSTOM',
    plan_name: plan?.name ?? 'Your own plan',
    config,
    idv: breakdown.idv,
    breakdown,
    total: breakdown.total,
  }
  app.quotes.push(quote)
  if (app.status === 'VERIFIED' || app.status === 'FLAGGED') app.status = 'QUOTED'
  save(app)
  return structuredClone(quote)
}

export async function submitApplication(id, quoteId) {
  await wait(800)
  const app = load(id)
  const quote = app.quotes.find((q) => q.id === quoteId)
  if (!quote) throw new ApiError(400, 'Choose a plan first.')
  app.submitted_quote = quote
  app.review_note = null
  if (app.flags.length || app.id_proof?.status === 'manual_entry') {
    app.status = 'IN_REVIEW'
  } else {
    app.status = 'ISSUED'
    app.policy_number = `FC-${new Date().getFullYear()}-${String(Math.floor(Math.random() * 1e6)).padStart(6, '0')}`
  }
  return save(app)
}
