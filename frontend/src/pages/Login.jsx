import { useState } from 'react'
import { useNavigate } from 'react-router'
import { phoneLogin } from '../api'

const inputClass =
  'mt-1 block w-full rounded-md border border-slate-300 px-3 py-2 text-slate-900 focus:border-sky-600 focus:outline-none focus:ring-1 focus:ring-sky-600'
const buttonClass =
  'w-full rounded-md bg-sky-700 px-4 py-2 font-medium text-white hover:bg-sky-800 disabled:cursor-not-allowed disabled:opacity-60'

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
    <main className="mx-auto max-w-sm p-6">
      <h1 className="text-2xl font-semibold text-slate-900">Log in</h1>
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
        <p role="alert" className="mt-4 text-sm text-red-700">
          {error}
        </p>
      )}
    </main>
  )
}
