import { useEffect, useState } from 'react'
import { BrowserRouter, Route, Routes } from 'react-router'
import { ensureCsrfCookie, getHealth } from './api'

function HealthBadge() {
  const [health, setHealth] = useState(null)
  const [error, setError] = useState(null)

  useEffect(() => {
    getHealth()
      .then(setHealth)
      .catch((err) => setError(err.message))
  }, [])

  if (error) {
    return <p className="text-sm text-red-700">API not reachable: {error}</p>
  }
  if (!health) {
    return <p className="text-sm text-slate-500">Checking services…</p>
  }
  const ai = health.ai_service
  return (
    <ul className="space-y-1 text-sm">
      <li className="text-emerald-700">API: {health.status}</li>
      <li className={ai.ok ? 'text-emerald-700' : 'text-amber-700'}>
        AI service: {ai.ok ? `ok (${ai.mode} mode)` : 'offline, the form still works without it'}
      </li>
    </ul>
  )
}

function Page({ title, children }) {
  return (
    <main className="mx-auto max-w-xl p-6">
      <h1 className="text-2xl font-semibold text-slate-900">{title}</h1>
      <div className="mt-2 text-slate-600">{children}</div>
    </main>
  )
}

function Home() {
  return (
    <Page title="FirstCover">
      <p>Motor insurance for your new car. The screens are built in step 8.</p>
      <div className="mt-6">
        <HealthBadge />
      </div>
    </Page>
  )
}

export default function App() {
  useEffect(() => {
    // Set the CSRF cookie before anything sends a POST.
    ensureCsrfCookie().catch(() => {})
  }, [])

  return (
    <BrowserRouter>
      <Routes>
        <Route path="/" element={<Home />} />
        <Route path="/login" element={<Page title="Log in">Login is built in step 3.</Page>} />
        <Route path="/ops" element={<Page title="Ops review">The review queue is built in step 10.</Page>} />
      </Routes>
    </BrowserRouter>
  )
}
