// Plain-language text for the codes the API returns, and money formatting.

const rupeeFormat = new Intl.NumberFormat('en-IN', { style: 'currency', currency: 'INR', maximumFractionDigits: 0 })

// 41335 -> "₹41,335"
export const rupees = (amount) => (amount == null ? '' : rupeeFormat.format(amount))

// The coverage slider runs from 90% to 110% of the standard IDV (A7). idv is Application.idv.
// Returns whole rupees, kept inside the band so Django never sees an amount it refuses.
export function coverageFor(percent, idv) {
  if (percent === 100) return idv.standard
  return Math.min(idv.max, Math.max(idv.min, Math.round((idv.standard * percent) / 100)))
}

// The slider position for a saved coverage amount.
export function percentFor(coverageAmount, idv) {
  if (!coverageAmount || !idv) return 100
  return Math.min(110, Math.max(90, Math.round((coverageAmount * 100) / idv.standard)))
}

export const INVOICE_FIELDS = [
  { name: 'buyer_name', label: 'Buyer name', autoComplete: 'name' },
  { name: 'make', label: 'Make' },
  { name: 'model', label: 'Model' },
  { name: 'variant', label: 'Variant' },
  { name: 'fuel', label: 'Fuel', options: ['petrol', 'diesel', 'cng', 'electric'] },
  { name: 'engine_cc', label: 'Engine size (cc)', type: 'number' },
  { name: 'ex_showroom_price', label: 'Ex-showroom price (₹)', type: 'number' },
  { name: 'chassis_no', label: 'Chassis number on the invoice' },
  { name: 'engine_no', label: 'Engine number', optional: true },
  { name: 'invoice_date', label: 'Invoice date', type: 'date' },
  { name: 'dealer_name', label: 'Dealer', optional: true },
]

// Reason codes for ops review (design section 5), as the customer sees them.
const FLAG_TEXT = {
  NAME_MISMATCH: 'The name on your invoice and your ID are different',
  UNKNOWN_MODEL: "Your car isn't in our price list yet",
  PRICE_MISMATCH: "The invoice price is different from our price list",
  CC_MISMATCH: "The engine size on the invoice is different from our price list",
  NOT_NEW: 'The invoice is more than 30 days old',
  FUTURE_INVOICE_DATE: 'The invoice date is in the future',
}
export const flagText = (code) => FLAG_TEXT[code] ?? code

// The same codes as the ops reviewer sees them (design section 5).
const REVIEW_TEXT = {
  NAME_MISMATCH: 'Buyer name on the invoice differs from the name on the ID',
  UNKNOWN_MODEL: 'Car is not in the price list',
  PRICE_MISMATCH: 'Ex-showroom price is more than 5% from the price list',
  CC_MISMATCH: 'Engine size differs from the price list',
  NOT_NEW: 'Invoice is more than 30 days old',
  FUTURE_INVOICE_DATE: 'Invoice is dated in the future',
}
export const reviewText = (code) => REVIEW_TEXT[code] ?? code

const PRIORITY_TEXT = {
  lowest_price: 'a low price',
  zero_dep: 'zero depreciation',
  engine_protection: 'engine protection',
  roadside_help: 'roadside help',
  invoice_value_back: 'return to invoice',
}

// Ranking reason codes (design section 7). Budget codes are shown on the card separately.
export function reasonText(code) {
  const [name, arg] = code.split(':')
  switch (name) {
    case 'MATCHED_PRIORITY':
      return `Has ${PRIORITY_TEXT[arg] ?? arg}, which you asked for`
    case 'FLOOD_AREA_ENGINE_COVER':
      return 'Engine protection, for roads that flood'
    case 'FLOOD_UNSURE_ENGINE_COVER':
      return 'Engine protection, in case roads flood'
    case 'LONG_TRIPS_ROADSIDE':
      return 'Roadside help for long trips'
    case 'DAILY_CITY_ROADSIDE':
      return 'Roadside help for daily driving'
    case 'STREET_PARKING_INVOICE_COVER':
      return 'Return to invoice, as the car is parked on the street'
    case 'LOWEST_PRICE_RANK':
      return arg === '1' ? 'The cheapest plan within your budget' : `Number ${arg} on price within your budget`
    default:
      return null
  }
}

export const ADDONS = [
  { code: 'ZD', name: 'Zero depreciation', needsOwnDamage: true, about: 'Replaced parts are paid in full, with no deduction for wear.' },
  { code: 'EP', name: 'Engine protection', needsOwnDamage: true, about: 'Covers engine damage from water getting in.' },
  { code: 'RTI', name: 'Return to invoice', needsOwnDamage: true, about: 'If the car is stolen or written off, pays the invoice value.' },
  { code: 'RSA', name: 'Roadside assistance', needsOwnDamage: false, about: 'Towing, flat tyre, battery jump-start, fuel delivery.' },
]

export const DEDUCTIBLES = [
  { value: 0, label: 'No, I pay nothing' },
  { value: 2500, label: 'Yes, up to ₹2,500' },
  { value: 5000, label: 'Yes, up to ₹5,000' },
]
