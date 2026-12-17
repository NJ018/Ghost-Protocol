import { useState } from 'react'
import { useNavigate } from 'react-router'
import { opsLogin } from '../../api'
import { Alert, Button, inputClass } from '../../components/ui'

// Ops reviewer login: username and password (docs/auth.md). 5 wrong passwords lock the
// account for 15 minutes.
export default function OpsLogin() {
  const navigate = useNavigate()
  const [username, setUsername] = useState('')
  const [password, setPassword] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState(null)

  async function handleSubmit(event) {
    event.preventDefault()
    setBusy(true)
    setError(null)
    try {
      await opsLogin(username.trim(), password)
      navigate('/ops', { replace: true })
    } catch (err) {
      setError(err.message)
      setPassword('')
      setBusy(false)
    }
  }

  return (
    <main className="fc-fade-in mx-auto max-w-sm p-6">
      <h1 className="text-2xl font-semibold text-slate-900">Ops review login</h1>
      <p className="mt-2 text-slate-600">For FirstCover staff who review flagged applications.</p>
      <form onSubmit={handleSubmit} className="mt-6 space-y-4">
        <label className="block text-sm font-medium text-slate-700">
          Username
          <input className={inputClass} autoComplete="username" value={username} onChange={(e) => setUsername(e.target.value)} required />
        </label>
        <label className="block text-sm font-medium text-slate-700">
          Password
          <input
            className={inputClass}
            type="password"
            autoComplete="current-password"
            value={password}
            onChange={(e) => setPassword(e.target.value)}
            required
          />
        </label>
        {error && <Alert>{error}</Alert>}
        <Button type="submit" busy={busy} disabled={!username.trim() || !password} className="w-full">
          Log in
        </Button>
      </form>
    </main>
  )
}
