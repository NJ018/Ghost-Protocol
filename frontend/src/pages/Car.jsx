import { useState } from 'react'
import { useNavigate } from 'react-router'
import { confirmVehicle, documentFileUrl, uploadDocument } from '../api'
import { stepPath, useApplication } from '../appState'
import UploadBox from '../components/UploadBox'
import { Alert, Button, Card, PageHeading, inputClass } from '../components/ui'
import { INVOICE_FIELDS, flagText } from '../labels'

const CONFIDENCE_THRESHOLD = 0.8 // design section 5: below this a field counts as unreadable

const toFormValues = (source) =>
  Object.fromEntries(INVOICE_FIELDS.map((f) => [f.name, source?.[f.name] == null ? '' : String(source[f.name])]))

const allConfirmed = (value) => Object.fromEntries(INVOICE_FIELDS.map((f) => [f.name, value]))

function startingValues(app) {
  if (app.vehicle) return toFormValues({ ...app.vehicle, buyer_name: app.invoice?.fields?.buyer_name })
  return toFormValues(app.invoice?.fields)
}

// The form values as the API takes them: numbers as numbers, empty optional fields as "".
function toRequestBody(values) {
  const body = {}
  for (const field of INVOICE_FIELDS) {
    const value = values[field.name].trim()
    body[field.name] = field.type === 'number' ? Math.round(Number(value)) : value
  }
  return body
}

function FieldInput({ field, value, onChange, invalid }) {
  if (field.options) {
    const options = value && !field.options.includes(value) ? [value, ...field.options] : field.options
    return (
      <select className={inputClass} value={value} onChange={onChange} required={!field.optional} aria-invalid={invalid || undefined}>
        <option value="">Choose…</option>
        {options.map((option) => (
          <option key={option} value={option}>
            {option}
          </option>
        ))}
      </select>
    )
  }
  return (
    <input
      className={inputClass}
      type={field.type ?? 'text'}
      inputMode={field.type === 'number' ? 'numeric' : undefined}
      min={field.type === 'number' ? 1 : undefined}
      step={field.type === 'number' ? 1 : undefined}
      autoComplete={field.autoComplete ?? 'off'}
      value={value}
      onChange={onChange}
      required={!field.optional}
      aria-invalid={invalid || undefined}
    />
  )
}

// Screen 2: upload the invoice, then review and confirm the extracted details.
export default function Car() {
  const { app, setApp } = useApplication()
  const navigate = useNavigate()
  const doc = app.invoice

  const [values, setValues] = useState(() => startingValues(app))
  const [confirmed, setConfirmed] = useState(() => allConfirmed(Boolean(app.vehicle)))
  const [uploading, setUploading] = useState(false)
  const [uploadError, setUploadError] = useState(null)
  const [saving, setSaving] = useState(false)
  const [saveError, setSaveError] = useState(null)
  const [fixes, setFixes] = useState([]) // customer-fixable problems from the last confirm
  const [flagged, setFlagged] = useState(null) // ops-review problems after a successful confirm

  async function handleUpload(file) {
    setUploading(true)
    setUploadError(null)
    setFixes([])
    setFlagged(null)
    try {
      const { document, application } = await uploadDocument(app.id, 'invoice', file)
      setApp(application)
      setValues(toFormValues(document.fields))
      setConfirmed(allConfirmed(false))
    } catch (err) {
      setUploadError(err.message)
    } finally {
      setUploading(false)
    }
  }

  async function handleConfirm(event) {
    event.preventDefault()
    setSaving(true)
    setSaveError(null)
    setFixes([])
    setFlagged(null)
    try {
      const { problems, application } = await confirmVehicle(app.id, toRequestBody(values))
      setApp(application)
      const customerFixes = problems.filter((p) => p.customer_can_fix)
      if (customerFixes.length) {
        setFixes(customerFixes)
        setConfirmed((c) => ({ ...c, chassis_no: false }))
      } else if (problems.length) {
        setFlagged(problems)
      } else {
        navigate(stepPath('id'))
      }
    } catch (err) {
      if (err.problems?.length) setFixes(err.problems)
      else setSaveError(err.message)
    } finally {
      setSaving(false)
    }
  }

  const wrongDocument = doc?.problems?.find((p) => p.code === 'WRONG_DOC_TYPE')
  const unreadable = doc?.problems?.find((p) => p.code === 'UNREADABLE_FIELD')
  const manualEntry = doc?.status === 'manual_entry'
  const showForm = Boolean(doc) && !wrongDocument
  const fileUrl = doc ? documentFileUrl(app.id, doc.id) : null

  const unsure = new Set(unreadable?.fields ?? [])
  if (doc && !manualEntry) {
    for (const field of INVOICE_FIELDS) {
      const confidence = doc.confidence?.[field.name]
      if (confidence != null && confidence < CONFIDENCE_THRESHOLD) unsure.add(field.name)
    }
  }
  const wrongFields = new Set(fixes.flatMap((p) => p.fields))
  const reviewFields = new Set(flagged?.flatMap((p) => p.fields))

  const missing = INVOICE_FIELDS.filter((f) => !f.optional && !values[f.name].trim())
  const unconfirmed = INVOICE_FIELDS.filter((f) => !confirmed[f.name])
  const canConfirm = missing.length === 0 && unconfirmed.length === 0

  function setField(name, value) {
    setValues((v) => ({ ...v, [name]: value }))
    setConfirmed((c) => ({ ...c, [name]: true })) // typing a value counts as checking it
    setFixes((current) => current.filter((p) => !p.fields.includes(name)))
    setFlagged(null) // changed after saving: confirm again
  }

  return (
    <div className="max-w-3xl space-y-6">
      <PageHeading title="Your car">
        Upload the dealer's invoice and we'll fill in your car's details. You check every one before we use it.
      </PageHeading>

      <Card className="space-y-6">
        <UploadBox
          label={doc ? 'Upload the invoice again' : 'Dealer invoice'}
          hint="A photo or scan: JPG, PNG or PDF, up to 5 MB."
          buttonLabel={doc ? 'Upload again' : 'Read my invoice'}
          busy={uploading}
          onUpload={handleUpload}
        />
        {uploadError && <Alert>{uploadError}</Alert>}
        {fileUrl && (
          <a href={fileUrl} target="_blank" rel="noreferrer" className="inline-block text-sm text-sky-700 hover:underline">
            View the invoice you uploaded
          </a>
        )}
      </Card>

      {wrongDocument && (
        <Alert tone="warning" title="That isn't the invoice">
          {wrongDocument.message} Use the upload button above to try again.
        </Alert>
      )}
      {manualEntry && (
        <Alert tone="info" title="Please type your car's details">
          We can't read invoices automatically right now. Copy the details from your invoice below.
        </Alert>
      )}
      {unreadable && (
        <Alert tone="warning" title="Some details were hard to read">
          {unreadable.message} The fields to check are highlighted.
        </Alert>
      )}

      {showForm && (
        <Card>
          <form onSubmit={handleConfirm}>
            <h2 className="text-lg font-semibold text-slate-900">Check your car's details</h2>
            <p className="mt-1 text-sm text-slate-600">
              Compare them with your invoice, correct anything that's wrong, then tick the box below.
            </p>

            <div className="mt-4 grid gap-3 sm:grid-cols-2">
              {INVOICE_FIELDS.map((field) => {
                const needsCheck = unsure.has(field.name) && !confirmed[field.name]
                const isWrong = wrongFields.has(field.name)
                const frame = isWrong
                  ? 'border-red-300 bg-red-50'
                  : needsCheck || reviewFields.has(field.name)
                    ? 'border-amber-300 bg-amber-50'
                    : 'border-slate-200'
                return (
                  <div key={field.name} className={`rounded-md border p-3 ${frame}`}>
                    <label className="block text-sm font-medium text-slate-700">
                      {field.label}
                      {field.optional && <span className="font-normal text-slate-500"> (optional)</span>}
                      <FieldInput
                        field={field}
                        value={values[field.name]}
                        onChange={(e) => setField(field.name, e.target.value)}
                        invalid={isWrong}
                      />
                    </label>
                    {needsCheck && (
                      <p className="mt-1 text-xs text-amber-800">We weren't sure we read this correctly. Please check it.</p>
                    )}
                  </div>
                )
              })}
            </div>

            <label className="mt-4 flex items-center gap-2 rounded-md border border-slate-200 bg-slate-50 p-3 text-sm font-medium text-slate-800">
              <input
                type="checkbox"
                className="h-4 w-4"
                checked={unconfirmed.length === 0}
                onChange={(e) => setConfirmed(allConfirmed(e.target.checked))}
              />
              I've checked these details against my invoice and they are correct
            </label>

            {fixes.length > 0 && (
              <Alert tone="warning" title="Please fix this" className="mt-4">
                <ul className="list-disc pl-5">
                  {fixes.map((p) => (
                    <li key={p.code}>{p.message}</li>
                  ))}
                </ul>
              </Alert>
            )}
            {saveError && <Alert className="mt-4">{saveError}</Alert>}

            {flagged ? (
              <div className="mt-4 space-y-4">
                <Alert tone="warning" title="Saved. These details need review">
                  <ul className="list-disc pl-5">
                    {flagged.map((p) => (
                      <li key={p.code}>{flagText(p.code)}</li>
                    ))}
                  </ul>
                  <p className="mt-2">You can still carry on and see your prices.</p>
                </Alert>
                <Button onClick={() => navigate(stepPath('id'))}>Continue to your ID</Button>
              </div>
            ) : (
              <div className="mt-6 flex flex-col gap-2 sm:flex-row sm:items-center sm:gap-4">
                <Button type="submit" busy={saving} disabled={!canConfirm}>
                  Confirm and continue
                </Button>
                {!canConfirm && (
                  <p className="text-sm text-slate-500">
                    {missing.length
                      ? `Fill in: ${missing.map((f) => f.label.toLowerCase()).join(', ')}.`
                      : 'Tick the box above to confirm the details.'}
                  </p>
                )}
              </div>
            )}
          </form>
        </Card>
      )}
    </div>
  )
}
