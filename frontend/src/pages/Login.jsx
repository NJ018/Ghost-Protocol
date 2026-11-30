import { useState } from 'react'
import { useNavigate } from 'react-router'
import { requestOtp, verifyOtp } from '../api'

const inputClass =
  'mt-1 block w-full rounded-md border border-slate-300 px-3 py-2 text-slate-900 focus:border-sky-600 focus:outline-none focus:ring-1 focus:ring-sky-600'
const buttonClass =
  'w-full rounded-md bg-sky-700 px-4 py-2 font-medium text-white hover:bg-sky-800 disabled:cursor-not-allowed disabled:opacity-60'

export default function Login() {
  const navigate = useNavigate()
  const [step, setStep] = useState('phone') // 'phone', then 'code'
  const [phone, setPhone] = useState('')
  const [code, setCode] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState(null)
  const [notice, setNotice] = useState(null)

  async function sendCode(event) {
    event?.preventDefault()
    setBusy(true)
    setError(null)
    try {
      const result = await requestOtp(phone)
      setStep('code')
      setCode('')
      setNotice(`Code sent. It works for ${Math.round(result.expires_in / 60)} minutes.`)
    } catch (err) {
      setError(err.message)
    } finally {
      setBusy(false)
    }
  }

  async function checkCode(event) {
    event.preventDefault()
    setBusy(true)
    setError(null)
    try {
      await verifyOtp(phone, code)
      navigate('/apply', { replace: true })
    } catch (err) {
      setError(err.message)
      setBusy(false)
    }
  }

  return (
    <main className="mx-auto max-w-sm p-6">
      <h1 className="text-2xl font-semibold text-slate-900">Log in</h1>
      <p className="mt-2 text-slate-600">We'll send a 6-digit code to your mobile number.</p>

      <p className="mt-4 rounded-md bg-amber-50 px-3 py-2 text-sm text-amber-900">
        Simulated OTP: no SMS is sent. The code is printed in the Django server log.
      </p>

      {step === 'phone' ? (
        <form onSubmit={sendCode} className="mt-6 space-y-4">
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
              required
            />
          </label>
          <button className={buttonClass} disabled={busy || !phone.trim()}>
            {busy ? 'Sending…' : 'Send code'}
          </button>
        </form>
      ) : (
        <form onSubmit={checkCode} className="mt-6 space-y-4">
          {notice && <p className="text-sm text-emerald-700">{notice}</p>}
          <label className="block text-sm font-medium text-slate-700">
            Code sent to {phone}
            <input
              className={`${inputClass} tracking-widest`}
              inputMode="numeric"
              autoComplete="one-time-code"
              pattern="\d{6}"
              maxLength={6}
              placeholder="123456"
              value={code}
              onChange={(e) => setCode(e.target.value.replace(/\D/g, ''))}
              autoFocus
              required
            />
          </label>
          <button className={buttonClass} disabled={busy || code.length !== 6}>
            {busy ? 'Checking…' : 'Log in'}
          </button>
          <div className="flex justify-between text-sm">
            <button
              type="button"
              className="text-sky-700 hover:underline"
              onClick={() => {
                setStep('phone')
                setError(null)
                setNotice(null)
              }}
            >
              Change number
            </button>
            <button type="button" className="text-sky-700 hover:underline" onClick={sendCode} disabled={busy}>
              Send a new code
            </button>
          </div>
        </form>
      )}

      {error && (
        <p role="alert" className="mt-4 text-sm text-red-700">
          {error}
        </p>
      )}
    </main>
  )
}
