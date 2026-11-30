import { useState } from 'react'
import { useNavigate } from 'react-router'
import { createApplication } from '../api'
import { resumeStep, stepPath, useApplication } from '../appState'
import { Alert, Button, Card, PageHeading, inputClass } from '../components/ui'

// Suggestions only: any city can be typed. These are the Zone A cities (backend/data/seed/zones.json).
const CITIES = ['Ahmedabad', 'Bengaluru', 'Chennai', 'Delhi', 'Hyderabad', 'Kolkata', 'Mumbai', 'Navi Mumbai', 'New Delhi', 'Pune']

// Screen 1: name, phone (from the login), email and city.
export default function Details() {
  const { me, app, setApp, reset } = useApplication()
  const navigate = useNavigate()
  const [form, setForm] = useState({ name: '', email: '', city: '' })
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState(null)

  const update = (field) => (event) => setForm((f) => ({ ...f, [field]: event.target.value }))

  async function handleSubmit(event) {
    event.preventDefault()
    setBusy(true)
    setError(null)
    try {
      const application = await createApplication({
        name: form.name.trim(),
        email: form.email.trim(),
        city: form.city.trim(),
      })
      setApp(application)
      navigate(stepPath('car'))
    } catch (err) {
      setError(err.message)
      setBusy(false)
    }
  }

  if (app) {
    const { customer } = app
    return (
      <div className="max-w-xl">
        <PageHeading title="Your details">These are saved with your application.</PageHeading>
        <Card>
          <dl className="grid grid-cols-[auto_1fr] gap-x-6 gap-y-2 text-sm">
            <dt className="text-slate-500">Name</dt>
            <dd className="text-slate-900">{customer.name}</dd>
            <dt className="text-slate-500">Mobile</dt>
            <dd className="text-slate-900">{customer.phone ?? me?.phone}</dd>
            <dt className="text-slate-500">Email</dt>
            <dd className="text-slate-900">{customer.email || 'Not given'}</dd>
            <dt className="text-slate-500">City</dt>
            <dd className="text-slate-900">
              {customer.city} <span className="text-slate-500">(rating zone {customer.zone})</span>
            </dd>
          </dl>
          <div className="mt-6 flex flex-wrap items-center gap-4">
            <Button onClick={() => navigate(stepPath(resumeStep(app)))}>Continue</Button>
            <Button
              variant="link"
              onClick={() => {
                if (window.confirm('Start a new application? This one stays saved, but you will not be able to come back to it here.')) reset()
              }}
            >
              Start a new application
            </Button>
          </div>
        </Card>
      </div>
    )
  }

  return (
    <div className="max-w-xl">
      <PageHeading title="Your details">We'll use these for your policy documents.</PageHeading>
      <Card>
        <form onSubmit={handleSubmit} className="space-y-4">
          <label className="block text-sm font-medium text-slate-700">
            Full name
            <input className={inputClass} autoComplete="name" value={form.name} onChange={update('name')} required maxLength={120} />
          </label>
          <label className="block text-sm font-medium text-slate-700">
            Mobile number
            <input className={inputClass} value={me?.phone ?? ''} disabled readOnly />
            <span className="mt-1 block font-normal text-slate-500">The number you logged in with.</span>
          </label>
          <label className="block text-sm font-medium text-slate-700">
            Email
            <input className={inputClass} type="email" autoComplete="email" value={form.email} onChange={update('email')} required />
          </label>
          <label className="block text-sm font-medium text-slate-700">
            City where the car will be registered
            <input className={inputClass} list="cities" autoComplete="address-level2" value={form.city} onChange={update('city')} required maxLength={80} />
            <datalist id="cities">
              {CITIES.map((city) => (
                <option key={city} value={city} />
              ))}
            </datalist>
            <span className="mt-1 block font-normal text-slate-500">Your city sets the rate for damage to your own car.</span>
          </label>
          {error && <Alert>{error}</Alert>}
          <Button type="submit" busy={busy} className="w-full sm:w-auto">
            Save and continue
          </Button>
        </form>
      </Card>
    </div>
  )
}
