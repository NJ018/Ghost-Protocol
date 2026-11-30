import { useState } from 'react'
import { useNavigate } from 'react-router'
import { phoneLogin } from '../api'

const inputClass =
  'mt-1.5 block w-full rounded-xl border border-slate-200 bg-white px-4 py-3 text-lg tracking-wide text-slate-900 shadow-sm transition focus:border-sky-500 focus:outline-none focus:ring-4 focus:ring-sky-100'
const buttonClass =
  'w-full rounded-full bg-gradient-to-r from-sky-600 to-violet-500 px-5 py-3 font-semibold text-white shadow-lg shadow-sky-600/25 transition hover:-translate-y-0.5 hover:shadow-xl active:scale-[0.98] disabled:cursor-not-allowed disabled:opacity-50 disabled:hover:translate-y-0'

// Demo login: the mobile number alone, no OTP. It gives the customer a session that owns
// their applications; it doesn't prove who they are.
export default function Login() {
  const navigate = useNavigate()
  const [phone, setPhone] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState(null)

  async function logIn(event) {
    event.preventDefault()
    setBusy(true)
    setError(null)
    try {
      await phoneLogin(phone)
      navigate('/apply', { replace: true })
    } catch (err) {
      setError(err.message)
      setBusy(false)
    }
  }

  return (
    <main className="fc-fade-in mx-auto flex min-h-screen max-w-md flex-col justify-center p-6">
      <div className="mb-8 flex items-center gap-2 text-xl font-bold tracking-tight text-slate-900">
        <span className="grid h-10 w-10 place-items-center rounded-2xl bg-gradient-to-br from-sky-600 to-violet-500 text-white shadow-lg shadow-sky-600/30">
          F
        </span>
        FirstCover
      </div>
      <div className="rounded-3xl border border-white/60 bg-white/80 p-8 shadow-2xl shadow-slate-900/10 ring-1 ring-slate-900/5 backdrop-blur-xl">
      <h1 className="bg-gradient-to-r from-slate-900 via-sky-800 to-violet-700 bg-clip-text text-3xl font-bold tracking-tight text-transparent">
        Insure your new car
      </h1>
      <p className="mt-2 text-slate-600">Enter your mobile number to start or continue your application.</p>

      <form onSubmit={logIn} className="mt-6 space-y-4">
        <label className="block text-sm font-medium text-slate-700">
          Mobile number
          <input
            className={inputClass}
            type="tel"
            inputMode="tel"
            autoComplete="tel"
            placeholder="98765 43210"
            value={phone}
            onChange={(e) => setPhone(e.target.value)}
            autoFocus
            required
          />
        </label>
        <button className={buttonClass} disabled={busy || !phone.trim()}>
          {busy ? 'Logging in…' : 'Log in'}
        </button>
      </form>

      {error && (
        <p role="alert" className="mt-4 rounded-xl border-l-4 border-red-400 bg-red-50 px-4 py-3 text-sm text-red-800">
          {error}
        </p>
      )}
      </div>
      <p className="mt-6 text-center text-xs text-slate-500">Demo app with synthetic data. No real policy is issued.</p>
    </main>
  )
}
