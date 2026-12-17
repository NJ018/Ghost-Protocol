import { useEffect, useRef, useState } from 'react'
import { Link, Navigate, Outlet, useLocation, useNavigate } from 'react-router'
import { logout, usingSampleApi } from '../api'
import { STEPS, reachableSteps, resumeStep, stepPath, useApplication } from '../appState'
import Brand from './Brand'
import { Alert, Button, Spinner } from './ui'

function Header({ me }) {
  const navigate = useNavigate()
  const [busy, setBusy] = useState(false)

  async function handleLogout() {
    setBusy(true)
    await logout().catch(() => {}) // the session may already have ended
    navigate('/login', { replace: true })
  }

  return (
    <header className="fc-header sticky top-0 z-20">
      <div className="fc-shell flex items-center justify-between gap-4 py-3">
        <Brand />
        <div className="flex items-center gap-3 text-sm text-slate-600">
          {me?.phone && <span className="hidden sm:inline">{me.phone}</span>}
          <Button variant="secondary" className="text-sm" onClick={handleLogout} busy={busy}>
            Log out
          </Button>
        </div>
      </div>
    </header>
  )
}

// The five steps. On a phone only the current step's name is shown, next to "Step n of 5".
function Progress({ current, reachable }) {
  const index = STEPS.findIndex((s) => s.id === current)
  const done = current === 'result'
  return (
    <nav aria-label="Progress" className="fc-progress">
      <p className="mb-2 text-sm text-slate-600 sm:hidden">
        {done ? 'Submitted' : `Step ${index + 1} of ${STEPS.length}: ${STEPS[index].label}`}
      </p>
      <ol className="flex gap-1 sm:gap-2">
        {STEPS.map((step, i) => {
          const isCurrent = step.id === current
          const isDone = done || i < index
          const bar = isCurrent
            ? 'bg-gradient-to-r from-sky-600 to-violet-500 shadow-sm shadow-sky-600/40'
            : isDone
              ? 'bg-sky-300'
              : 'bg-slate-200/80'
          const text = isCurrent ? 'font-semibold text-sky-900' : 'text-slate-600'
          const content = (
            <>
              <span className={`block h-2 rounded-full transition-all ${bar}`} />
              <span className={`mt-2 hidden text-sm sm:block ${text}`}>
                {i + 1}. {step.label}
              </span>
            </>
          )
          return (
            <li key={step.id} className="flex-1" aria-current={isCurrent ? 'step' : undefined}>
              {!isCurrent && reachable.has(step.id) ? (
                <Link to={stepPath(step.id)} className="block hover:opacity-80">
                  {content}
                </Link>
              ) : (
                <span className="block">{content}</span>
              )}
              <span className="sr-only">{isDone ? ' (done)' : ''}</span>
            </li>
          )
        })}
      </ol>
    </nav>
  )
}

function DocumentChecklist() {
  return (
    <aside aria-labelledby="documents-ready" className="fc-document-checklist hidden lg:block">
      <img src="/images/road-ahead.webp" width="1120" height="840" alt="" loading="lazy" />
      <div className="p-6">
        <h2 id="documents-ready" className="text-base font-bold text-sky-900">Have these ready</h2>
        <ul className="mt-2 list-disc space-y-1 pl-5 text-sm text-slate-700">
          <li>Dealer invoice</li>
          <li>ID proof</li>
        </ul>
        <p className="mt-3 text-xs text-slate-600">JPG, PNG or PDF, up to 5 MB each.</p>
      </div>
    </aside>
  )
}

const DOCUMENT_STEPS = new Set(['details', 'car', 'id'])

// The frame around the five screens: header, progress, and a guard that sends the customer to
// the furthest screen they can open when they ask for one they can't open yet.
export default function ApplyLayout() {
  const { me, app, state, error } = useApplication()
  const location = useLocation()
  const current = location.pathname.split('/')[2] // 'details', 'car', ...; undefined on /apply
  const screenRef = useRef(null)

  useEffect(() => {
    screenRef.current?.focus({ preventScroll: true })
  }, [current, state])

  let body
  if (state === 'loading') {
    body = <Spinner label="Loading your application…" />
  } else if (state === 'error') {
    body = (
      <Alert title="We couldn't load your application">
        <p>{error}</p>
        <Button variant="link" className="mt-2" onClick={() => window.location.reload()}>
          Try again
        </Button>
      </Alert>
    )
  } else {
    const reachable = reachableSteps(app)
    if (!current || !reachable.has(current)) {
      return <Navigate to={stepPath(resumeStep(app))} replace />
    }
    const showChecklist = DOCUMENT_STEPS.has(current)
    body = (
      <>
        <Progress current={current} reachable={reachable} />
        <div className={showChecklist ? 'fc-application-grid' : undefined}>
          <div key={current} ref={screenRef} tabIndex={-1} className="fc-fade-in min-w-0 outline-none">
            <Outlet />
          </div>
          {showChecklist && <DocumentChecklist />}
        </div>
      </>
    )
  }

  return (
    <div className="min-h-screen">
      <Header me={me} />
      {usingSampleApi && (
        <p className="bg-amber-100 px-4 py-1 text-center text-xs text-amber-900">
          Sample mode: application data comes from sampleApi.js, not Django.
        </p>
      )}
      <main className="fc-shell py-8 sm:py-10">{body}</main>
    </div>
  )
}
