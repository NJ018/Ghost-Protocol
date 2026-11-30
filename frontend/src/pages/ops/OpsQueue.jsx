import { useEffect, useState } from 'react'
import { Link, useLocation } from 'react-router'
import { getOpsQueue } from '../../api'
import { Alert, Button, Spinner } from '../../components/ui'
import { reviewText, rupees } from '../../labels'

function waitingFor(iso) {
  const minutes = Math.max(0, Math.round((Date.now() - new Date(iso).getTime()) / 60000))
  if (minutes < 60) return `${minutes} min`
  const hours = Math.round(minutes / 60)
  return hours < 48 ? `${hours} h` : `${Math.round(hours / 24)} days`
}

// The applications waiting for a decision, the longest-waiting first.
export default function OpsQueue() {
  const location = useLocation()
  const notice = location.state?.notice
  const [items, setItems] = useState(null)
  const [error, setError] = useState(null)
  const [attempt, setAttempt] = useState(0)

  useEffect(() => {
    let cancelled = false
    getOpsQueue()
      .then((data) => {
        if (!cancelled) {
          setItems(data)
          setError(null)
        }
      })
      .catch((err) => !cancelled && setError(err.message))
    return () => {
      cancelled = true
    }
  }, [attempt])

  return (
    <div className="space-y-4">
      <div className="flex items-center justify-between gap-4">
        <h1 className="text-2xl font-semibold text-slate-900">Review queue</h1>
        <Button variant="secondary" onClick={() => setAttempt((n) => n + 1)}>
          Refresh
        </Button>
      </div>
      {notice && <Alert tone="success">{notice}</Alert>}
      {error && <Alert title="Couldn't load the queue">{error}</Alert>}
      {!items && !error && <Spinner label="Loading the queue…" />}
      {items && items.length === 0 && <p className="text-slate-600">Nothing waiting for review.</p>}
      {items && items.length > 0 && (
        <ul className="divide-y divide-slate-200 overflow-hidden rounded-lg border border-slate-200 bg-white">
          {items.map((item) => (
            <li key={item.id}>
              <Link to={`/ops/applications/${item.id}`} className="flex flex-col gap-2 p-4 hover:bg-slate-50 sm:flex-row sm:items-center sm:justify-between">
                <div>
                  <p className="font-medium text-slate-900">
                    {item.customer_name || 'Unnamed customer'}
                    {item.car && <span className="font-normal text-slate-500"> · {item.car}</span>}
                  </p>
                  <ul className="mt-1 flex flex-wrap gap-1">
                    {item.reasons.map((code) => (
                      <li key={code} title={reviewText(code)} className="rounded bg-amber-100 px-2 py-0.5 text-xs font-medium text-amber-900">
                        {code}
                      </li>
                    ))}
                    {item.reasons.length === 0 && (
                      <li className="rounded bg-slate-100 px-2 py-0.5 text-xs text-slate-700">No reason code: check the documents</li>
                    )}
                  </ul>
                </div>
                <div className="text-sm text-slate-600 sm:text-right">
                  {item.plan_name && (
                    <p>
                      {item.plan_name}, {rupees(item.total)}
                    </p>
                  )}
                  <p>Waiting {waitingFor(item.in_review_since)}</p>
                </div>
              </Link>
            </li>
          ))}
        </ul>
      )}
    </div>
  )
}
