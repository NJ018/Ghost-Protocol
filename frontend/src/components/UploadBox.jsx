import { useId, useState } from 'react'
import { Alert, Button } from './ui'

const MAX_BYTES = 5 * 1024 * 1024
const TYPES = ['image/jpeg', 'image/png', 'application/pdf']

// Picks one JPG, PNG or PDF up to 5 MB and hands it to onUpload. Django checks the file again
// by its content; checking here just saves the customer a wasted upload.
export default function UploadBox({ label, hint, buttonLabel, busy, onUpload }) {
  const inputId = useId()
  const [file, setFile] = useState(null)
  const [error, setError] = useState(null)

  function handleChange(event) {
    const picked = event.target.files?.[0] ?? null
    setError(null)
    if (picked && !TYPES.includes(picked.type)) {
      setError('Please choose a JPG, PNG or PDF file.')
      setFile(null)
    } else if (picked && picked.size > MAX_BYTES) {
      setError('That file is larger than 5 MB. Please choose a smaller photo or scan.')
      setFile(null)
    } else {
      setFile(picked)
    }
  }

  return (
    <div>
      <label htmlFor={inputId} className="block text-sm font-medium text-slate-700">
        {label}
      </label>
      {hint && <p className="text-sm text-slate-500">{hint}</p>}
      <div className="mt-2 flex flex-col gap-3 sm:flex-row sm:items-center">
        <input
          id={inputId}
          type="file"
          accept="image/jpeg,image/png,application/pdf"
          onChange={handleChange}
          disabled={busy}
          className="block w-full text-sm text-slate-700 file:mr-3 file:rounded-md file:border-0 file:bg-slate-100 file:px-3 file:py-2 file:font-medium file:text-slate-800 hover:file:bg-slate-200"
        />
        <Button onClick={() => onUpload(file)} disabled={!file} busy={busy} className="shrink-0">
          {busy ? 'Reading…' : buttonLabel}
        </Button>
      </div>
      {error && <Alert className="mt-3">{error}</Alert>}
    </div>
  )
}
