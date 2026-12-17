import { useState } from 'react'
import { Link, useNavigate } from 'react-router'
import { uploadDocument } from '../api'
import { stepPath, useApplication } from '../appState'
import UploadBox from '../components/UploadBox'
import { Alert, Button, Card, PageHeading } from '../components/ui'

// Never more than the last 4 digits, even if the API ever sent more (A14).
const maskedId = (last4) => `•••• •••• ${String(last4 ?? '').replace(/\D/g, '').slice(-4) || '????'}`

function formatDate(iso) {
  if (!iso) return 'Not read'
  const date = new Date(`${iso}T00:00:00`)
  return Number.isNaN(date.getTime()) ? iso : date.toLocaleDateString('en-IN', { day: 'numeric', month: 'long', year: 'numeric' })
}

// Screen 3: upload an ID proof and show the name we read from it.
export default function IdProof() {
  const { app, setApp } = useApplication()
  const navigate = useNavigate()
  const doc = app.id_proof
  const [uploading, setUploading] = useState(false)
  const [error, setError] = useState(null)

  async function handleUpload(file) {
    setUploading(true)
    setError(null)
    try {
      const { application } = await uploadDocument(app.id, 'id_proof', file)
      setApp(application)
    } catch (err) {
      setError(err.message)
    } finally {
      setUploading(false)
    }
  }

  const problems = doc?.problems ?? []
  const toFix = problems.filter((p) => p.customer_can_fix)
  const forReview = problems.filter((p) => !p.customer_can_fix && p.code !== 'NAME_MISMATCH')
  const nameMismatch = doc?.status === 'extracted' && app.flags.includes('NAME_MISMATCH')
  const canContinue = Boolean(doc) && doc.status !== 'needs_reupload'

  return (
    <div className="max-w-xl space-y-6">
      <PageHeading title="Your ID">
        Upload a government ID, such as Aadhaar, PAN or a passport. We read your name and date of birth and keep only
        the last 4 digits of the ID number.
      </PageHeading>

      <Card>
        <UploadBox
          label={doc ? 'Upload your ID again' : 'ID proof'}
          hint="A photo or scan: JPG, PNG or PDF, up to 5 MB."
          buttonLabel={doc ? 'Upload again' : 'Read my ID'}
          busy={uploading}
          onUpload={handleUpload}
        />
        {error && <Alert className="mt-4">{error}</Alert>}
        {nameMismatch && (
          <Alert tone="warning" title="The names on your invoice and ID don’t match" className="mt-4">
            <p>Check that both documents are yours. You can upload a replacement ID above. If you submit with this mismatch, a reviewer will check both documents.</p>
            <Link to={stepPath('car')} className="mt-2 inline-block font-semibold underline underline-offset-4">
              Check your invoice
            </Link>
          </Alert>
        )}
      </Card>

      {toFix.map((p) => (
        <Alert key={p.code} tone="warning" title="Please upload your ID again">
          {p.message}
        </Alert>
      ))}

      {doc?.status === 'manual_entry' && (
        <Alert tone="warning" title="We can't read ID documents right now">
          Try again in a minute. Or carry on: a reviewer will check your ID by hand when you submit, which takes longer.
        </Alert>
      )}

      {forReview.map((p) => (
        <Alert key={p.code} tone="warning" title="This needs review">
          {p.message} You can still carry on and see your prices.
        </Alert>
      ))}

      {doc?.status === 'extracted' && (
        <Card>
          <h2 className="text-lg font-semibold text-slate-900">What we read</h2>
          <dl className="mt-3 grid grid-cols-[auto_1fr] gap-x-6 gap-y-2 text-sm">
            <dt className="text-slate-500">Name</dt>
            <dd className="font-medium text-slate-900">{doc.fields.full_name ?? 'Not read'}</dd>
            <dt className="text-slate-500">Date of birth</dt>
            <dd className="text-slate-900">{formatDate(doc.fields.date_of_birth)}</dd>
            <dt className="text-slate-500">ID number</dt>
            <dd className="font-mono text-slate-900">{maskedId(doc.fields.id_last4)}</dd>
          </dl>
        </Card>
      )}

      {canContinue && <Button onClick={() => navigate(stepPath('needs'))}>Continue</Button>}
    </div>
  )
}
