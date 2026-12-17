import { useState } from 'react'
import { useNavigate } from 'react-router'
import { phoneLogin } from '../api'
import Brand from '../components/Brand'
import { Alert, Button, inputClass } from '../components/ui'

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
    <>
      <header className="fc-header">
        <div className="fc-shell py-3.5"><Brand /></div>
      </header>
      <main className="fc-shell fc-fade-in py-10 sm:py-16">
        <div className="fc-login-panel">
          <div className="fc-login-photo">
            <img src="/images/road-ahead.webp" width="1120" height="840" alt="" />
          </div>
          <div className="fc-login-form">
            <h1 className="fc-section-title">Insure your new car</h1>
            <p className="mt-3 text-slate-600">Enter your mobile number to start or continue your application.</p>

            <form onSubmit={logIn} className="mt-7 space-y-4">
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
              {error && <Alert>{error}</Alert>}
              <Button type="submit" busy={busy} disabled={!phone.trim()} className="w-full">
                {busy ? 'Logging in…' : 'Log in'}
              </Button>
            </form>
            <p className="mt-6 text-xs text-slate-600">Demo app with synthetic data. No real policy is issued.</p>
          </div>
        </div>
      </main>
    </>
  )
}
