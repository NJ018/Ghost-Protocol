import { useState } from 'react'
import { useNavigate } from 'react-router'
import { getApplication, savePreferences } from '../api'
import { stepPath, useApplication } from '../appState'
import { Alert, Button, Card, Choice, PageHeading, inputClass } from '../components/ui'
import { DEDUCTIBLES, coverageFor, percentFor, rupees } from '../labels'

// The questions and their answers are the preference keys in design section 7.
const COVER_LEVELS = [
  { value: 'my_car_too', label: 'My car too, and damage I cause to others' },
  { value: 'legal_minimum', label: 'Only damage I cause to others (the legal minimum)' },
]
const USAGES = [
  { value: 'daily_city', label: 'Daily, in the city' },
  { value: 'occasional', label: 'Now and then' },
  { value: 'long_trips', label: 'Long trips' },
]
const PARKING = [
  { value: 'covered', label: 'Covered or in a garage' },
  { value: 'street', label: 'On the street' },
]
const FLOOD = [
  { value: 'yes', label: 'Yes' },
  { value: 'no', label: 'No' },
  { value: 'not_sure', label: 'Not sure' },
]
const PRIORITIES = [
  { value: 'lowest_price', label: 'The lowest price' },
  { value: 'zero_dep', label: 'Full claims, with no cut for wear (zero depreciation)' },
  { value: 'engine_protection', label: 'Engine protection against water damage' },
  { value: 'roadside_help', label: 'Roadside help' },
  { value: 'invoice_value_back', label: 'The full invoice value back if the car is stolen' },
]
const MAX_PRIORITIES = 3
const MAX_ASK = 500

function startingAnswers(saved, idv) {
  return {
    cover_level: saved?.cover_level ?? null,
    budget_max: saved?.budget_max != null ? String(saved.budget_max) : '',
    percent: percentFor(saved?.coverage_amount, idv),
    usage: saved?.usage ?? null,
    parking: saved?.parking ?? null,
    flood_area: saved?.flood_area ?? null,
    priorities: saved?.priorities ?? [],
    deductible: saved?.deductible ?? null,
    ask: saved?.ask ?? '',
  }
}

// Where the assistant from step 10 will sit, next to the questions.
function AssistantPanel() {
  return (
    <aside className="rounded-lg border border-dashed border-slate-300 bg-white p-4 text-sm text-slate-500 lg:sticky lg:top-6">
      <h2 className="font-semibold text-slate-700">Assistant</h2>
      <p className="mt-1">
        Soon you'll be able to describe what you need in your own words here, and the assistant will fill in the
        questions for you. For now, answer the questions on this page.
      </p>
    </aside>
  )
}

// Screen 4: the questions that rank the plans.
export default function Needs() {
  const { app, setApp } = useApplication()
  const navigate = useNavigate()
  const idv = app.idv
  // The API keeps the answers under preferences.keys; the sample API stores them flat.
  const [answers, setAnswers] = useState(() => startingAnswers(app.preferences?.keys ?? app.preferences, idv))
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState(null)

  const set = (key) => (value) => setAnswers((a) => ({ ...a, [key]: value }))
  const ownDamage = answers.cover_level === 'my_car_too'
  const budget = Number(answers.budget_max)
  const budgetValid = Number.isInteger(budget) && budget > 0
  const canSubmit = answers.cover_level && budgetValid

  function togglePriority(value) {
    setAnswers((a) => ({
      ...a,
      priorities: a.priorities.includes(value) ? a.priorities.filter((p) => p !== value) : [...a.priorities, value],
    }))
  }

  async function handleSubmit(event) {
    event.preventDefault()
    setBusy(true)
    setError(null)
    const keys = {
      cover_level: answers.cover_level,
      budget_max: budget,
      coverage_amount: ownDamage && idv ? coverageFor(answers.percent, idv) : null,
      usage: ownDamage ? answers.usage : null,
      parking: ownDamage ? answers.parking : null,
      flood_area: ownDamage ? answers.flood_area : null,
      priorities: ownDamage ? answers.priorities : answers.priorities.filter((p) => p === 'lowest_price'),
      deductible: ownDamage ? answers.deductible : null,
      ask: answers.ask.trim() || null,
    }
    try {
      await savePreferences(app.id, keys)
      // The save answers with the keys only, not the application: load the application again,
      // so the steps still see the car and ID (otherwise the step guard sends you back to step 2).
      setApp(await getApplication(app.id))
      navigate(stepPath('plans'))
    } catch (err) {
      setError(err.message)
      setBusy(false)
    }
  }

  return (
    <div>
      <PageHeading title="What you need">A few questions, so we can show you the plans that fit you best.</PageHeading>
      <div className="grid gap-6 lg:grid-cols-[minmax(0,1fr)_18rem] lg:items-start">
        <Card>
          <form onSubmit={handleSubmit} className="space-y-6">
            <Choice
              legend="What do you want covered?"
              name="cover_level"
              options={COVER_LEVELS}
              value={answers.cover_level}
              onChange={set('cover_level')}
              required
            />

            <label className="block text-sm font-medium text-slate-800">
              What's the most you want to pay now, including tax?
              <div className="relative mt-1 max-w-xs">
                <span className="pointer-events-none absolute inset-y-0 left-3 flex items-center text-slate-500">₹</span>
                <input
                  className={inputClass.replace('mt-1 ', '').replace('px-3', 'pr-3 pl-7')}
                  type="number"
                  inputMode="numeric"
                  min={1}
                  step={1}
                  value={answers.budget_max}
                  onChange={(e) => set('budget_max')(e.target.value)}
                  required
                  placeholder="42000"
                />
              </div>
            </label>

            {ownDamage && (
              <>
                {idv && (
                  <label className="block text-sm font-medium text-slate-800">
                    How much should the policy pay if the car is stolen or written off?
                    <span className="mt-1 block text-2xl font-semibold text-slate-900">
                      {rupees(coverageFor(answers.percent, idv))}
                    </span>
                    <input
                      type="range"
                      className="mt-2 w-full accent-sky-700"
                      min={90}
                      max={110}
                      step={1}
                      value={answers.percent}
                      onChange={(e) => set('percent')(Number(e.target.value))}
                    />
                    <span className="flex justify-between text-xs font-normal text-slate-500">
                      <span>{rupees(idv.min)}</span>
                      <span>Standard {rupees(idv.standard)}</span>
                      <span>{rupees(idv.max)}</span>
                    </span>
                    <span className="mt-1 block font-normal text-slate-500">
                      The standard amount is your car's ex-showroom price less 5%. A higher amount costs a little more.
                    </span>
                  </label>
                )}

                <Choice legend="How will you mostly use the car?" name="usage" options={USAGES} value={answers.usage} onChange={set('usage')} />
                <Choice legend="Where is the car parked at night?" name="parking" options={PARKING} value={answers.parking} onChange={set('parking')} />
                <Choice
                  legend="Does water collect on roads in your area during the monsoon?"
                  name="flood_area"
                  options={FLOOD}
                  value={answers.flood_area}
                  onChange={set('flood_area')}
                />

                <fieldset>
                  <legend className="text-sm font-medium text-slate-800">Pick up to 3 things that matter most</legend>
                  <div className="mt-2 space-y-2">
                    {PRIORITIES.map((option) => {
                      const checked = answers.priorities.includes(option.value)
                      const full = !checked && answers.priorities.length >= MAX_PRIORITIES
                      return (
                        <label key={option.value} className={`flex items-center gap-2 text-sm ${full ? 'text-slate-400' : 'text-slate-700'}`}>
                          <input type="checkbox" className="h-4 w-4" checked={checked} disabled={full} onChange={() => togglePriority(option.value)} />
                          {option.label}
                        </label>
                      )
                    })}
                  </div>
                </fieldset>

                <Choice
                  legend="Would you pay the first part of a claim yourself for a lower price?"
                  name="deductible"
                  options={DEDUCTIBLES}
                  value={answers.deductible}
                  onChange={set('deductible')}
                />
              </>
            )}

            <label className="block text-sm font-medium text-slate-800">
              Anything else we should know? <span className="font-normal text-slate-500">(optional)</span>
              <textarea
                className={`${inputClass} min-h-20`}
                maxLength={MAX_ASK}
                value={answers.ask}
                onChange={(e) => set('ask')(e.target.value)}
              />
              <span className="mt-1 block text-right text-xs font-normal text-slate-500">
                {answers.ask.length}/{MAX_ASK}
              </span>
            </label>

            {error && <Alert>{error}</Alert>}
            <Button type="submit" busy={busy} disabled={!canSubmit}>
              Show my plans
            </Button>
          </form>
        </Card>
        <AssistantPanel />
      </div>
    </div>
  )
}
