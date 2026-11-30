import { useEffect, useState } from 'react'
import { Link, useNavigate } from 'react-router'
import { createQuote, getRecommendations, submitApplication } from '../api'
import { stepPath, useApplication } from '../appState'
import CustomBuilder from '../components/CustomBuilder'
import PriceBreakdown from '../components/PriceBreakdown'
import { Alert, Button, Card, PageHeading, Spinner } from '../components/ui'
import { flagText, reasonText, rupees } from '../labels'

function BudgetBadge({ plan }) {
  if (plan.reasons.some((r) => r.code === 'NO_BUDGET_GIVEN')) return null
  if (plan.within_budget) {
    return <span className="rounded-full bg-emerald-100 px-2 py-0.5 text-xs font-medium text-emerald-800">Within your budget</span>
  }
  const percent = plan.over_budget_percent != null ? ` (${plan.over_budget_percent}%)` : ''
  return (
    <span className="rounded-full bg-amber-100 px-2 py-0.5 text-xs font-medium text-amber-900">
      {rupees(plan.over_budget_by)} over your budget{percent}
    </span>
  )
}

function PlanCard({ plan, rank, selected, choosing, onChoose }) {
  const reasons = plan.reasons.map((r) => reasonText(r.code)).filter(Boolean)
  return (
    <article
      className={`flex flex-col rounded-lg border bg-white p-4 shadow-sm ${selected ? 'border-sky-700 ring-2 ring-sky-700' : 'border-slate-200'}`}
    >
      {rank === 1 && <p className="mb-1 text-xs font-semibold uppercase tracking-wide text-sky-700">Best match</p>}
      <h3 className="text-lg font-semibold text-slate-900">{plan.name}</h3>
      <p className="mt-1">
        <span className="text-2xl font-semibold text-slate-900">{rupees(plan.total)}</span>
        <span className="text-sm text-slate-500"> including GST</span>
      </p>
      <div className="mt-2">
        <BudgetBadge plan={plan} />
      </div>
      <p className="mt-3 text-sm text-slate-600">{plan.summary.replace(/\bRs (?=\d)/g, '₹')}</p>
      {reasons.length > 0 && (
        <ul className="mt-3 space-y-1 text-sm text-slate-700">
          {reasons.map((text) => (
            <li key={text} className="flex gap-2">
              <span className="text-emerald-600" aria-hidden="true">✓</span>
              {text}
            </li>
          ))}
        </ul>
      )}
      <details className="mt-3 text-sm">
        <summary className="cursor-pointer text-sky-700 hover:underline">Price breakdown</summary>
        <div className="mt-2">
          <PriceBreakdown breakdown={plan.price} />
        </div>
      </details>
      <div className="mt-auto pt-4">
        <Button
          className="w-full"
          variant={selected ? 'secondary' : 'primary'}
          busy={choosing}
          disabled={selected}
          onClick={() => onChoose(plan.code)}
        >
          {selected ? 'Chosen' : 'Choose this plan'}
        </Button>
      </div>
    </article>
  )
}

function Recommended({ result, selectedQuote, choosing, onChoose }) {
  const isSelected = (code) => selectedQuote?.plan_code === code
  return (
    <div className="space-y-6">
      {!result.budget_applied && (
        <Alert tone="info">You didn't give a budget, so we haven't left out any plans on price.</Alert>
      )}
      {result.no_plan_in_budget && (
        <Alert tone="warning" title="No plan fits your budget">
          The cheapest plan for you costs {rupees(result.cheapest_total)}, more than your budget of{' '}
          {rupees(result.budget_max)}. You could raise your budget, lower the coverage amount or pay part of each claim
          yourself. <Link to={stepPath('needs')} className="font-medium underline">Change your answers</Link>
        </Alert>
      )}
      <div className="grid gap-4 md:grid-cols-3">
        {result.plans.map((plan, i) => (
          <PlanCard
            key={plan.code}
            plan={plan}
            rank={result.no_plan_in_budget ? null : i + 1}
            selected={isSelected(plan.code)}
            choosing={choosing === plan.code}
            onChoose={onChoose}
          />
        ))}
      </div>
      {result.just_over_budget && (
        <section>
          <h2 className="text-lg font-semibold text-slate-900">Just over your budget</h2>
          <p className="text-sm text-slate-600">This plan matches more of what you asked for, for a little more.</p>
          <div className="mt-3 grid gap-4 md:grid-cols-3">
            <PlanCard
              plan={result.just_over_budget}
              selected={isSelected(result.just_over_budget.code)}
              choosing={choosing === result.just_over_budget.code}
              onChoose={onChoose}
            />
          </div>
        </section>
      )}
    </div>
  )
}

// Screen 5: the top plans or a custom plan, then submit.
export default function Plans() {
  const { app, setApp } = useApplication()
  const navigate = useNavigate()
  const [tab, setTab] = useState('recommended')
  const [result, setResult] = useState(null)
  const [loadError, setLoadError] = useState(null)
  const [attempt, setAttempt] = useState(0)
  const [choosing, setChoosing] = useState(null) // code of the plan being priced
  const [selected, setSelected] = useState(null) // the chosen Quote
  const [error, setError] = useState(null)
  const [submitting, setSubmitting] = useState(false)

  useEffect(() => {
    let cancelled = false
    getRecommendations(app.id)
      .then((r) => !cancelled && setResult(r))
      .catch((err) => !cancelled && setLoadError(err.message))
    return () => {
      cancelled = true
    }
  }, [app.id, attempt])

  async function choosePlan(code) {
    setChoosing(code)
    setError(null)
    try {
      setSelected(await createQuote(app.id, { plan_code: code }))
    } catch (err) {
      setError(err.message)
    } finally {
      setChoosing(null)
    }
  }

  async function handleSubmit() {
    setSubmitting(true)
    setError(null)
    try {
      setApp(await submitApplication(app.id, selected.id))
      navigate(stepPath('result'))
    } catch (err) {
      setError(err.message)
      setSubmitting(false)
    }
  }

  const tabClass = (id) =>
    `rounded-t-md border-b-2 px-4 py-2 text-sm font-medium ${
      tab === id ? 'border-sky-700 text-sky-900' : 'border-transparent text-slate-500 hover:text-slate-800'
    }`

  return (
    <div className="pb-32">
      <PageHeading title="Choose and submit">
        Prices include 3 years of third-party cover, personal accident cover and 18% GST.
      </PageHeading>

      <div role="tablist" className="mb-6 flex gap-2 border-b border-slate-200">
        <button type="button" role="tab" aria-selected={tab === 'recommended'} className={tabClass('recommended')} onClick={() => setTab('recommended')}>
          Recommended for you
        </button>
        <button type="button" role="tab" aria-selected={tab === 'custom'} className={tabClass('custom')} onClick={() => setTab('custom')}>
          Build your own
        </button>
      </div>

      {tab === 'recommended' &&
        (loadError ? (
          <Alert title="We couldn't load your plans">
            <p>{loadError}</p>
            <Button
              variant="link"
              className="mt-2"
              onClick={() => {
                setLoadError(null)
                setAttempt((n) => n + 1)
              }}
            >
              Try again
            </Button>
          </Alert>
        ) : result ? (
          <Recommended result={result} selectedQuote={selected} choosing={choosing} onChoose={choosePlan} />
        ) : (
          <Spinner label="Finding the plans that fit you…" />
        ))}

      {tab === 'custom' && (
        <Card>
          <CustomBuilder app={app} selectedQuote={selected} onChoose={setSelected} />
        </Card>
      )}

      {error && <Alert className="mt-6">{error}</Alert>}

      {selected && (
        <div className="fixed inset-x-0 bottom-0 border-t border-slate-200 bg-white/95 px-4 py-3 shadow-lg backdrop-blur">
          <div className="mx-auto flex max-w-5xl flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
            <div className="text-sm">
              <p className="text-slate-900">
                Your choice: <span className="font-semibold">{selected.plan_name}</span>, {rupees(selected.total)} including GST
              </p>
              {app.flags.length > 0 ? (
                <p className="text-slate-600">
                  Before your policy is issued, a reviewer will check: {app.flags.map(flagText).join('; ')}.
                </p>
              ) : (
                <p className="text-slate-600">Payment and policy issue are simulated in this demo.</p>
              )}
            </div>
            <Button onClick={handleSubmit} busy={submitting} className="shrink-0">
              Submit application
            </Button>
          </div>
        </div>
      )}
    </div>
  )
}
