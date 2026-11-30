import { useEffect, useState } from 'react'
import { BrowserRouter, Link, Navigate, Route, Routes } from 'react-router'
import { ensureCsrfCookie, getHealth } from './api'
import { STEPS } from './appState'
import ApplicationProvider from './components/ApplicationProvider'
import ApplyLayout from './components/ApplyLayout'
import OpsLayout from './components/OpsLayout'
import Car from './pages/Car'
import Details from './pages/Details'
import IdProof from './pages/IdProof'
import Login from './pages/Login'
import Needs from './pages/Needs'
import OpsLogin from './pages/ops/OpsLogin'
import OpsQueue from './pages/ops/OpsQueue'
import OpsReview from './pages/ops/OpsReview'
import Plans from './pages/Plans'
import Result from './pages/Result'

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
      <p>Insurance for your new car in about 10 minutes. Upload your invoice and we fill in the details for you.</p>
      <ol className="mt-4 list-decimal space-y-1 pl-5 text-sm">
        {STEPS.map((step) => (
          <li key={step.id}>{step.label}</li>
        ))}
      </ol>
      <Link
        to="/apply"
        className="mt-6 inline-block rounded-md bg-sky-700 px-4 py-2 font-medium text-white hover:bg-sky-800"
      >
        Start or continue
      </Link>
      <div className="mt-8 border-t border-slate-200 pt-4">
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
        <Route path="/login" element={<Login />} />
        <Route
          path="/apply"
          element={
            <ApplicationProvider>
              <ApplyLayout />
            </ApplicationProvider>
          }
        >
          <Route path="details" element={<Details />} />
          <Route path="car" element={<Car />} />
          <Route path="id" element={<IdProof />} />
          <Route path="needs" element={<Needs />} />
          <Route path="plans" element={<Plans />} />
          <Route path="result" element={<Result />} />
        </Route>
        <Route path="/ops/login" element={<OpsLogin />} />
        <Route path="/ops" element={<OpsLayout />}>
          <Route index element={<OpsQueue />} />
          <Route path="applications/:id" element={<OpsReview />} />
        </Route>
        <Route path="*" element={<Navigate to="/" replace />} />
      </Routes>
    </BrowserRouter>
  )
}
