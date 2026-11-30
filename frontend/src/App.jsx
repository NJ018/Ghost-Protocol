import { useEffect, useState } from 'react'
import { BrowserRouter, Link, Route, Routes, useNavigate } from 'react-router'
import { ensureCsrfCookie, getHealth, getMe, logout } from './api'
import Login from './pages/Login'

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

function SessionBar() {
  const navigate = useNavigate()
  const [me, setMe] = useState(undefined) // undefined while loading, null when logged out

  useEffect(() => {
    getMe()
      .then(setMe)
      .catch(() => setMe(null))
  }, [])

  async function handleLogout() {
    await logout().catch(() => {})
    setMe(null)
    navigate('/login')
  }

  if (me === undefined) return null
  if (me === null) {
    return (
      <Link to="/login" className="font-medium text-sky-700 hover:underline">
        Log in
      </Link>
    )
  }
  return (
    <p className="text-sm text-slate-700">
      Logged in as {me.phone ?? me.username}.{' '}
      <button onClick={handleLogout} className="font-medium text-sky-700 hover:underline">
        Log out
      </button>
    </p>
  )
}

function Home() {
  return (
    <Page title="FirstCover">
      <p>Motor insurance for your new car. The screens are built in step 9.</p>
      <div className="mt-6 space-y-4">
        <SessionBar />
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
        <Route path="/ops" element={<Page title="Ops review">The review queue is built in step 11.</Page>} />
      </Routes>
    </BrowserRouter>
  )
}
