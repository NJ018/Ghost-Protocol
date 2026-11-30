import { useEffect, useState } from 'react'
import { Link, useNavigate, useParams } from 'react-router'
import { decideApplication, getOpsApplication, opsDocumentFileUrl } from '../../api'
import PriceBreakdown from '../../components/PriceBreakdown'
import { Alert, Button, Card, Spinner, inputClass } from '../../components/ui'
import { reviewText, rupees } from '../../labels'

const LOW_CONFIDENCE = 0.8
const MAX_NOTE = 1000

const show = (value) => (value === null || value === undefined || value === '' ? '—' : String(value))

// The uploaded document itself. PDFs open in a new tab: Django doesn't allow framing pages.
function DocumentViewer({ applicationId, documents }) {
  const available = [
    ['invoice', 'Invoice'],
    ['id_proof', 'ID'],
  ].filter(([key]) => documents[key])
  const [tab, setTab] = useState(available[0]?.[0])
  const doc = documents[tab]

  if (!doc) return <Alert tone="warning">No documents were uploaded.</Alert>
  const src = opsDocumentFileUrl(applicationId, doc.id)
  return (
    <Card className="lg:sticky lg:top-4">
      <div className="mb-3 flex items-center justify-between gap-2">
        <div className="flex gap-2">
          {available.map(([key, label]) => (
            <Button key={key} variant={tab === key ? 'primary' : 'secondary'} className="text-sm" onClick={() => setTab(key)}>
              {label}
            </Button>
          ))}
        </div>
        <a href={src} target="_blank" rel="noreferrer" className="text-sm text-sky-700 hover:underline">
          Open full size
        </a>
      </div>
      {doc.status === 'manual_entry' && (
        <Alert tone="warning" className="mb-3">
          The AI couldn't read this document. Check it by eye.
        </Alert>
      )}
      {doc.file_type === 'pdf' ? (
        <p className="text-sm text-slate-600">
          This is a PDF.{' '}
          <a href={src} target="_blank" rel="noreferrer" className="text-sky-700 underline">
            Open it in a new tab
          </a>
          .
        </p>
      ) : (
        <img src={src} alt={`Uploaded ${tab === 'invoice' ? 'invoice' : 'ID'}`} className="max-h-[75vh] w-full rounded border border-slate-200 object-contain" />
      )}
    </Card>
  )
}

const RESULT_STYLE = {
  pass: 'bg-emerald-100 text-emerald-800',
  flag: 'bg-amber-100 text-amber-900',
  not_checked: 'bg-slate-200 text-slate-700',
}
const RESULT_LABEL = { pass: 'Pass', flag: 'Flagged', not_checked: 'Check by hand' }

function Checks({ checks }) {
  return (
    <Card>
      <h2 className="font-semibold text-slate-900">Checks</h2>
      <div className="mt-3 overflow-x-auto">
        <table className="w-full text-left text-sm">
          <thead className="text-slate-500">
            <tr>
              <th className="py-1 pr-3 font-medium">Check</th>
              <th className="py-1 pr-3 font-medium">Value</th>
              <th className="py-1 pr-3 font-medium">Compared with</th>
              <th className="py-1 font-medium">Result</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-slate-100 align-top">
            {checks.map((c) => (
              <tr key={c.check}>
                <td className="py-2 pr-3 text-slate-700">
                  {c.check}
                  {c.note && <p className="text-xs text-slate-500">{c.note}</p>}
                </td>
                <td className="py-2 pr-3 text-slate-900">{show(c.value)}</td>
                <td className="py-2 pr-3 text-slate-900">{show(c.against)}</td>
                <td className="py-2">
                  <span className={`whitespace-nowrap rounded px-2 py-0.5 text-xs font-medium ${RESULT_STYLE[c.result]}`}>
                    {c.code ?? RESULT_LABEL[c.result]}
                  </span>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </Card>
  )
}

function InvoiceFields({ fields }) {
  return (
    <Card>
      <h2 className="font-semibold text-slate-900">Invoice: what the AI read and what the customer confirmed</h2>
      <div className="mt-3 overflow-x-auto">
        <table className="w-full text-left text-sm">
          <thead className="text-slate-500">
            <tr>
              <th className="py-1 pr-3 font-medium">Field</th>
              <th className="py-1 pr-3 font-medium">AI read</th>
              <th className="py-1 pr-3 font-medium">Confidence</th>
              <th className="py-1 font-medium">Confirmed</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-slate-100">
            {fields.map((f) => {
              const low = f.confidence != null && f.confidence < LOW_CONFIDENCE
              return (
                <tr key={f.name}>
                  <td className="py-1.5 pr-3 text-slate-600">{f.label}</td>
                  <td className="py-1.5 pr-3 text-slate-900">{show(f.read)}</td>
                  <td className={`py-1.5 pr-3 ${low ? 'font-medium text-amber-700' : 'text-slate-600'}`}>
                    {f.confidence == null ? '—' : f.confidence.toFixed(2)}
                  </td>
                  <td className={`py-1.5 ${f.changed_by_customer ? 'font-medium text-sky-800' : 'text-slate-900'}`}>
                    {show(f.confirmed)}
                    {f.changed_by_customer && <span className="ml-1 text-xs">(changed)</span>}
                  </td>
                </tr>
              )
            })}
          </tbody>
        </table>
      </div>
    </Card>
  )
}

function DecisionPanel({ application, onDecided }) {
  const [note, setNote] = useState('')
  const [busy, setBusy] = useState(null) // the decision being sent
  const [error, setError] = useState(null)

  async function decide(decision) {
    if (decision !== 'approve' && !note.trim()) {
      setError('Write a note for the customer to reject or ask for more.')
      return
    }
    setBusy(decision)
    setError(null)
    try {
      onDecided(await decideApplication(application.id, decision, note.trim()))
    } catch (err) {
      setError(err.message)
      setBusy(null)
    }
  }

  return (
    <Card>
      <h2 className="font-semibold text-slate-900">Decision</h2>
      <label className="mt-3 block text-sm font-medium text-slate-700">
        Note for the customer <span className="font-normal text-slate-500">(needed to reject or ask for more)</span>
        <textarea className={`${inputClass} min-h-24`} maxLength={MAX_NOTE} value={note} onChange={(e) => setNote(e.target.value)} />
      </label>
      {error && <Alert className="mt-3">{error}</Alert>}
      <div className="mt-4 flex flex-wrap gap-3">
        <Button onClick={() => decide('approve')} busy={busy === 'approve'} disabled={Boolean(busy)}>
          Approve and issue
        </Button>
        <Button variant="secondary" onClick={() => decide('ask_customer')} busy={busy === 'ask_customer'} disabled={Boolean(busy)}>
          Ask the customer
        </Button>
        <Button
          variant="secondary"
          className="border-red-300 text-red-800 hover:bg-red-50"
          onClick={() => decide('reject')}
          busy={busy === 'reject'}
          disabled={Boolean(busy)}
        >
          Reject
        </Button>
      </div>
    </Card>
  )
}

const DONE_TEXT = {
  approve: (r) => `Approved. Policy ${r.policy_number} is issued.`,
  ask_customer: () => 'Sent back to the customer with your note.',
  reject: () => 'Rejected. The customer sees your note.',
}

// One application in review: documents, values, checks and the decision.
export default function OpsReview() {
  const { id } = useParams()
  const navigate = useNavigate()
  const [application, setApplication] = useState(null)
  const [error, setError] = useState(null)

  useEffect(() => {
    let cancelled = false
    getOpsApplication(id)
      .then((data) => !cancelled && setApplication(data))
      .catch((err) =>
        !cancelled && setError(err.status === 404 ? 'This application is not in review any more, or it does not exist.' : err.message),
      )
    return () => {
      cancelled = true
    }
  }, [id])

  if (error) {
    return (
      <div className="space-y-4">
        <Alert>{error}</Alert>
        <Link to="/ops" className="text-sky-700 hover:underline">
          Back to the queue
        </Link>
      </div>
    )
  }
  if (!application) return <Spinner label="Loading the application…" />

  const { customer, id_fields: idFields, quote } = application
  const reasons = application.review?.reasons?.length ? application.review.reasons : application.flags

  return (
    <div className="space-y-4">
      <Link to="/ops" className="text-sm text-sky-700 hover:underline">
        ← Back to the queue
      </Link>
      <div>
        <h1 className="text-2xl font-semibold text-slate-900">{customer.name || 'Unnamed customer'}</h1>
        <p className="text-sm text-slate-600">
          {customer.city} (zone {customer.zone}) · {customer.phone} · {customer.email || 'no email'} · Application{' '}
          <span className="font-mono">{application.id}</span>
        </p>
      </div>

      {reasons.length > 0 ? (
        <Alert tone="warning" title="Why this needs review">
          <ul className="list-disc pl-5">
            {reasons.map((code) => (
              <li key={code}>
                <span className="font-mono text-xs">{code}</span>: {reviewText(code)}
              </li>
            ))}
          </ul>
        </Alert>
      ) : (
        <Alert tone="info">No reason code was recorded. Check the documents and the checks below.</Alert>
      )}

      <div className="grid gap-4 lg:grid-cols-2 lg:items-start">
        <DocumentViewer applicationId={application.id} documents={application.documents} />
        <div className="space-y-4">
          <Checks checks={application.checks} />
          <InvoiceFields fields={application.invoice_fields} />
          <Card>
            <h2 className="font-semibold text-slate-900">ID</h2>
            <dl className="mt-3 grid grid-cols-[auto_1fr] gap-x-6 gap-y-1 text-sm">
              <dt className="text-slate-500">Name</dt>
              <dd className="text-slate-900">{show(idFields.full_name)}</dd>
              <dt className="text-slate-500">Date of birth</dt>
              <dd className="text-slate-900">{show(idFields.date_of_birth)}</dd>
              <dt className="text-slate-500">ID number</dt>
              <dd className="font-mono text-slate-900">{idFields.id_last4 ? `•••• ${idFields.id_last4}` : '—'}</dd>
            </dl>
          </Card>
          {quote && (
            <Card>
              <h2 className="font-semibold text-slate-900">
                Chosen plan: {quote.plan_name}, {rupees(quote.total)}
              </h2>
              {quote.breakdown?.lines?.length > 0 && (
                <details className="mt-2 text-sm">
                  <summary className="cursor-pointer text-sky-700 hover:underline">Price breakdown</summary>
                  <div className="mt-2">
                    <PriceBreakdown breakdown={quote.breakdown} />
                  </div>
                </details>
              )}
            </Card>
          )}
          {application.status === 'IN_REVIEW' ? (
            <DecisionPanel
              application={application}
              onDecided={(result) => navigate('/ops', { state: { notice: DONE_TEXT[result.decision](result) } })}
            />
          ) : (
            <Alert tone="info">This application is {application.status}, so there's nothing to decide.</Alert>
          )}
        </div>
      </div>
    </div>
  )
}
