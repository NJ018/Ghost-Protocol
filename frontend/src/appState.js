// The customer's current application, shared by the five screens, and which screens they
// can open. ApplicationProvider (components/ApplicationProvider.jsx) fills the context.

import { createContext, useContext } from 'react'

export const ApplicationContext = createContext(null)

// { me, app, setApp(application), refresh(), reset(), state: 'loading' | 'ready' | 'error', error }
// app is null until screen 1 creates the application.
export function useApplication() {
  const context = useContext(ApplicationContext)
  if (!context) throw new Error('useApplication needs an ApplicationProvider')
  return context
}

export const STEPS = [
  { id: 'details', label: 'Your details' },
  { id: 'car', label: 'Your car' },
  { id: 'id', label: 'Your ID' },
  { id: 'needs', label: 'What you need' },
  { id: 'plans', label: 'Choose and submit' },
]

export const stepPath = (id) => `/apply/${id}`

// Submitted and waiting for, or past, a decision: only the result screen makes sense.
const FINAL = new Set(['IN_REVIEW', 'ISSUED', 'REJECTED'])

export const isSubmitted = (app) => Boolean(app && FINAL.has(app.status))

// The screens the customer can open now: each needs the one before it to be done.
export function reachableSteps(app) {
  if (!app) return new Set(['details'])
  if (isSubmitted(app)) return new Set(['result'])
  const steps = new Set(['details', 'car'])
  if (app.vehicle) steps.add('id')
  if (app.vehicle && app.id_proof && app.id_proof.status !== 'needs_reupload') steps.add('needs')
  if (steps.has('needs') && app.preferences) steps.add('plans')
  // An ops reviewer asked for more: the result screen says what.
  if (app.submitted_quote && app.status === 'NEEDS_CUSTOMER_ACTION') steps.add('result')
  return steps
}

// Where to send a customer who comes back: the furthest screen they can open.
export function resumeStep(app) {
  const steps = reachableSteps(app)
  return ['result', 'plans', 'needs', 'id', 'car', 'details'].find((id) => steps.has(id))
}
