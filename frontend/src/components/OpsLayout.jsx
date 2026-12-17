import { useEffect, useState } from 'react'
import { Link, Navigate, Outlet, useLocation, useNavigate } from 'react-router'
import { getMe, logout } from '../api'
import { Alert, Button, Spinner } from './ui'

const STAFF = new Set(['ops_reviewer', 'admin'])

// The frame around the ops screens. Sends anyone not logged in to the ops login, and shows a
// message to customers instead of the queue. The API checks the role again on every call.
export default function OpsLayout() {
  const navigate = useNavigate()
  const { pathname } = useLocation()
  const [me, setMe] = useState(undefined) // undefined while loading, null when logged out
  const [error, setError] = useState(null)
  const [leaving, setLeaving] = useState(false)

  useEffect(() => {
    let cancelled = false
    getMe()
      .then((user) => !cancelled && setMe(user))
      .catch((err) => {
        if (cancelled) return
        if (err.status === 403) setMe(null)
        else setError(err.message)
      })
    return () => {
      cancelled = true
    }
  }, [])

  async function handleLogout() {
    setLeaving(true)
    await logout().catch(() => {})
    navigate('/ops/login', { replace: true })
  }

  if (me === null) return <Navigate to="/ops/login" replace />

  let body
  if (error) body = <Alert title="Couldn't check your login">{error}</Alert>
  else if (me === undefined) body = <Spinner label="Loading…" />
  else if (!STAFF.has(me.role)) {
    body = (
      <Alert tone="warning" title="This screen is for ops reviewers">
        You're logged in as a customer. <Link to="/apply" className="font-medium underline">Go to your application</Link>
      </Alert>
    )
  } else {
    body = (
      <div key={pathname} className="fc-fade-in">
        <Outlet context={{ me }} />
      </div>
    )
  }

  return (
    <div className="min-h-screen">
      <header className="border-b border-slate-200 bg-slate-900 text-white">
        <div className="mx-auto flex max-w-7xl items-center justify-between gap-4 px-4 py-3">
          <Link to="/ops" className="font-semibold">
            FirstCover <span className="font-normal text-slate-300">ops review</span>
          </Link>
          {me && (
            <div className="flex items-center gap-3 text-sm">
              <span className="hidden text-slate-300 sm:inline">{me.username ?? me.phone}</span>
              <Button variant="secondary" className="text-sm" onClick={handleLogout} busy={leaving}>
                Log out
              </Button>
            </div>
          )}
        </div>
      </header>
      <main className="mx-auto max-w-7xl px-4 py-6">{body}</main>
    </div>
  )
}
