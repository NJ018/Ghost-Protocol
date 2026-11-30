import { useEffect, useState } from 'react'
import { createQuote } from '../api'
import { ADDONS, coverageFor, percentFor, rupees } from '../labels'
import PriceBreakdown from './PriceBreakdown'
import { Alert, Button, Choice, Spinner } from './ui'

const COVER_LEVELS = [
  { value: 'my_car_too', label: 'My car and others' },
  { value: 'legal_minimum', label: 'Only others (legal minimum)' },
]
const DEDUCTIBLE_OPTIONS = [
  { value: 0, label: '₹0' },
  { value: 2500, label: '₹2,500' },
  { value: 5000, label: '₹5,000' },
]
const PRICE_DELAY_MS = 300 // wait for the customer to stop moving the slider before pricing

// "Build your own" (design section 7, "Custom plan"). Django prices every change and saves it as
// a quote; this component never works out a price itself.
export default function CustomBuilder({ app, selectedQuote, onChoose }) {
  const idv = app.idv
  const prefs = app.preferences?.keys ?? app.preferences // the API nests the answers under keys
  const [cover, setCover] = useState(() => ({
    cover_level: prefs?.cover_level ?? 'my_car_too',
    percent: percentFor(prefs?.coverage_amount, idv),
    addons: [],
    deductible: 0,
  }))
  // The last answer from Django, and which configuration it was for.
  const [priced, setPriced] = useState({ key: null, quote: null, error: null })

  const ownDamage = cover.cover_level === 'my_car_too'
  const config = {
    cover_level: cover.cover_level,
    coverage_amount: idv ? coverageFor(cover.percent, idv) : null,
    addons: cover.addons,
    deductible: ownDamage ? cover.deductible : 0,
  }
  const configKey = JSON.stringify(config) // re-price only when something actually changed
  const { quote, error } = priced
  const pricing = priced.key !== configKey

  useEffect(() => {
    let cancelled = false
    const timer = setTimeout(async () => {
      try {
        const result = await createQuote(app.id, { plan_code: 'CUSTOM', ...JSON.parse(configKey) })
        if (!cancelled) setPriced({ key: configKey, quote: result, error: null })
      } catch (err) {
        if (!cancelled) setPriced({ key: configKey, quote: null, error: err.message })
      }
    }, PRICE_DELAY_MS)
    return () => {
      cancelled = true
      clearTimeout(timer)
    }
  }, [app.id, configKey])

  function setCoverLevel(level) {
    setCover((c) => ({
      ...c,
      cover_level: level,
      // Zero depreciation, engine protection and return to invoice need own-damage cover.
      addons: level === 'legal_minimum' ? c.addons.filter((code) => !ADDONS.find((a) => a.code === code).needsOwnDamage) : c.addons,
      deductible: level === 'legal_minimum' ? 0 : c.deductible,
    }))
  }

  function toggleAddon(code) {
    setCover((c) => ({
      ...c,
      addons: c.addons.includes(code) ? c.addons.filter((a) => a !== code) : [...c.addons, code],
    }))
  }

  const chosen = quote && selectedQuote?.id === quote.id

  return (
    <div className="grid gap-6 md:grid-cols-2">
      <div className="space-y-6">
        <Choice legend="What do you want covered?" name="custom_cover_level" options={COVER_LEVELS} value={cover.cover_level} onChange={setCoverLevel} />

        {ownDamage && idv && (
          <label className="block text-sm font-medium text-slate-800">
            Coverage amount: <span className="font-semibold">{rupees(config.coverage_amount)}</span>
            <input
              type="range"
              className="mt-2 w-full accent-sky-700"
              min={90}
              max={110}
              step={1}
              value={cover.percent}
              onChange={(e) => setCover((c) => ({ ...c, percent: Number(e.target.value) }))}
            />
            <span className="flex justify-between text-xs font-normal text-slate-500">
              <span>{rupees(idv.min)}</span>
              <span>{rupees(idv.max)}</span>
            </span>
          </label>
        )}

        <fieldset>
          <legend className="text-sm font-medium text-slate-800">Add-ons</legend>
          <div className="mt-2 space-y-3">
            {ADDONS.map((addon) => {
              const unavailable = !ownDamage && addon.needsOwnDamage
              return (
                <label key={addon.code} className={`flex gap-2 text-sm ${unavailable ? 'text-slate-400' : 'text-slate-700'}`}>
                  <input
                    type="checkbox"
                    className="mt-0.5 h-4 w-4"
                    checked={cover.addons.includes(addon.code)}
                    disabled={unavailable}
                    onChange={() => toggleAddon(addon.code)}
                  />
                  <span>
                    <span className="font-medium">{addon.name}</span>
                    <span className="block">{unavailable ? 'Needs cover for your own car.' : addon.about}</span>
                  </span>
                </label>
              )
            })}
          </div>
        </fieldset>

        {ownDamage && (
          <Choice
            legend="You pay the first part of each claim"
            hint="A higher amount lowers the price of cover for your own car."
            name="custom_deductible"
            options={DEDUCTIBLE_OPTIONS}
            value={cover.deductible}
            onChange={(value) => setCover((c) => ({ ...c, deductible: value }))}
          />
        )}
      </div>

      <div className="rounded-lg border border-slate-200 bg-slate-50 p-4">
        <h3 className="font-semibold text-slate-900">Your plan</h3>
        <div className="mt-3 min-h-40" aria-live="polite">
          {error ? (
            <Alert>{error}</Alert>
          ) : quote ? (
            <div className={pricing ? 'opacity-50' : ''}>
              <PriceBreakdown breakdown={quote.breakdown} />
            </div>
          ) : (
            <Spinner label="Pricing…" />
          )}
        </div>
        <Button className="mt-4 w-full" variant={chosen ? 'secondary' : 'primary'} disabled={!quote || pricing || Boolean(error) || chosen} onClick={() => onChoose(quote)}>
          {chosen ? 'Chosen' : 'Choose this plan'}
        </Button>
      </div>
    </div>
  )
}
