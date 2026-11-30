import { useCallback, useEffect, useMemo, useState } from 'react'
import { useNavigate } from 'react-router'
import { getApplication, getMe } from '../api'
import { ApplicationContext } from '../appState'

// Checks the customer is logged in, then loads the application they were working on.
// The application ID is kept in localStorage per user, so a reload or a new login carries on.
export default function ApplicationProvider({ children }) {
  const navigate = useNavigate()
  const [me, setMe] = useState(null)
  const [app, setAppState] = useState(null)
  const [state, setState] = useState('loading') // 'loading' | 'ready' | 'error'
  const [error, setError] = useState(null)

  const storageKey = me ? `firstcover.application.${me.id}` : null

  useEffect(() => {
    let cancelled = false
    async function load() {
      try {
        const user = await getMe()
        if (user.role !== 'customer') {
          throw new Error('This part of FirstCover is for customers. Ops reviewers use the review screen at /ops.')
        }
        const key = `firstcover.application.${user.id}`
        const savedId = localStorage.getItem(key)
        let application = null
        if (savedId) {
          try {
            application = await getApplication(savedId)
          } catch (err) {
            if (err.status !== 404) throw err
            localStorage.removeItem(key) // gone, or someone else's: start a new one
          }
        }
        if (cancelled) return
        setMe(user)
        setAppState(application)
        setState('ready')
      } catch (err) {
        if (cancelled) return
        if (err.status === 403) {
          navigate('/login', { replace: true })
          return
        }
        setError(err.message)
        setState('error')
      }
    }
    load()
    return () => {
      cancelled = true
    }
  }, [navigate])

  const setApp = useCallback(
    (application) => {
      if (storageKey && application?.id) localStorage.setItem(storageKey, application.id)
      setAppState(application)
    },
    [storageKey],
  )

  const refresh = useCallback(async () => {
    if (!app) return null
    const application = await getApplication(app.id)
    setAppState(application)
    return application
  }, [app])

  const reset = useCallback(() => {
    if (storageKey) localStorage.removeItem(storageKey)
    setAppState(null)
  }, [storageKey])

  const value = useMemo(
    () => ({ me, app, setApp, refresh, reset, state, error }),
    [me, app, setApp, refresh, reset, state, error],
  )
  return <ApplicationContext.Provider value={value}>{children}</ApplicationContext.Provider>
}
