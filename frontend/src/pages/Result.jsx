import { useState } from 'react'
import { useNavigate } from 'react-router'
import { stepPath, useApplication } from '../appState'
import PriceBreakdown from '../components/PriceBreakdown'
import { Alert, Button, Card, PageHeading } from '../components/ui'
import { flagText, rupees } from '../labels'

function QuoteSummary({ quote }) {
  if (!quote) return null
  return (
    <Card>
      <h2 className="text-lg font-semibold text-slate-900">{quote.plan_name}</h2>
      <p className="text-sm text-slate-600">{rupees(quote.total)} including GST</p>
      <details className="mt-3 text-sm">
        <summary className="cursor-pointer text-sky-700 hover:underline">Price breakdown</summary>
        <div className="mt-2">
          <PriceBreakdown breakdown={quote.breakdown} />
        </div>
      </details>
    </Card>
  )
}

// After submitting: issued, in review, rejected, or what the customer needs to do.
export default function Result() {
  const { app, refresh } = useApplication()
  const navigate = useNavigate()
  const [checking, setChecking] = useState(false)
  const [error, setError] = useState(null)

  async function checkAgain() {
    setChecking(true)
    setError(null)
    try {
      await refresh()
    } catch (err) {
      setError(err.message)
    } finally {
      setChecking(false)
    }
  }

  const quote = app.submitted_quote

  if (app.status === 'ISSUED') {
    return (
      <div className="max-w-xl space-y-6">
        <PageHeading title="Your policy is issued" />
        <Alert tone="success" title="You're covered">
          <p>
            Policy number <span className="font-mono text-base font-semibold">{app.policy_number}</span>
          </p>
        </Alert>
        <QuoteSummary quote={quote} />
        <p className="text-sm text-slate-500">This is a demo: payment and the policy itself are simulated.</p>
      </div>
    )
  }

  if (app.status === 'IN_REVIEW') {
    return (
      <div className="max-w-xl space-y-6">
        <PageHeading title="A reviewer is checking your application" />
        <Alert tone="info">
          {app.flags.length > 0 ? (
            <>
              <p>Before we can issue your policy, someone from our team will check:</p>
              <ul className="mt-2 list-disc pl-5">
                {app.flags.map((code) => (
                  <li key={code}>{flagText(code)}</li>
                ))}
              </ul>
            </>
          ) : (
            <p>Someone from our team will check your documents before we issue your policy.</p>
          )}
          <p className="mt-2">You don't need to do anything now. Check back here for the result.</p>
        </Alert>
        <QuoteSummary quote={quote} />
        {error && <Alert>{error}</Alert>}
        <Button variant="secondary" onClick={checkAgain} busy={checking}>
          Check for an update
        </Button>
      </div>
    )
  }

  if (app.status === 'REJECTED') {
    return (
      <div className="max-w-xl space-y-6">
        <PageHeading title="We can't offer you a policy for this car" />
        <Alert tone="warning">
          <p>{app.review_note || 'Our reviewer could not accept the documents for this car.'}</p>
        </Alert>
        <QuoteSummary quote={quote} />
      </div>
    )
  }

  // NEEDS_CUSTOMER_ACTION after a reviewer asked for more.
  return (
    <div className="max-w-xl space-y-6">
      <PageHeading title="We need something from you" />
      <Alert tone="warning" title="Note from our reviewer">
        <p>{app.review_note || 'Please check your documents and upload them again.'}</p>
      </Alert>
      <div className="flex flex-wrap gap-3">
        <Button onClick={() => navigate(stepPath('car'))}>Update your car's details</Button>
        <Button variant="secondary" onClick={() => navigate(stepPath('id'))}>
          Upload your ID again
        </Button>
      </div>
    </div>
  )
}
