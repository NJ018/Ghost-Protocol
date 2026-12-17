import { useEffect, useState } from 'react'
import { Link } from 'react-router'
import { getHealth } from '../api'
import Brand from '../components/Brand'

const OVERVIEW = [
  {
    title: 'Upload your documents',
    details: 'Add your dealer invoice and an ID. We’ll read the details and ask you to check them.',
  },
  {
    title: 'Choose your cover',
    details: 'Compare recommended plans and their prices, or build your own with the add-ons you need.',
  },
  {
    title: 'Submit your application',
    details: 'See your policy status right away. If your documents need a closer look, we’ll tell you what happens next.',
  },
]

function ServiceStatus() {
  const [health, setHealth] = useState(null)
  const [error, setError] = useState(null)

  useEffect(() => {
    getHealth()
      .then(setHealth)
      .catch((err) => setError(err.message))
  }, [])

  if (error) return <p role="status" className="text-sm text-red-700">API unavailable. {error}</p>
  if (!health) return <p role="status" className="text-sm text-slate-600">Checking services…</p>

  const ai = health.ai_service
  return (
    <ul aria-label="Service status" className="flex flex-wrap gap-x-5 gap-y-2 text-xs text-slate-600">
      <li className="fc-status"><span aria-hidden="true" />API online</li>
      <li className={ai.ok ? 'fc-status' : 'fc-status fc-status-offline'}>
        <span aria-hidden="true" />
        {ai.ok ? `AI online (${ai.mode} mode)` : 'AI offline. You can still fill in the form.'}
      </li>
    </ul>
  )
}

export default function Home() {
  return (
    <>
      <header className="fc-header">
        <div className="fc-shell flex items-center justify-between gap-4 py-3.5">
          <Brand />
          <nav aria-label="Main navigation" className="flex items-center gap-6 text-sm font-semibold">
            <a href="#how-it-works" className="hidden text-slate-600 hover:text-sky-800 sm:inline">How it works</a>
            <Link to="/apply" className="fc-outline-link">Resume application</Link>
          </nav>
        </div>
      </header>

      <main className="fc-shell fc-fade-in">
        <section className="fc-hero" aria-labelledby="hero-title">
          <div>
            <p className="fc-eyebrow">New car insurance</p>
            <h1 id="hero-title" className="fc-hero-title">
              New car.<br />
              <em>Get it covered.</em>
            </h1>
            <p className="mt-5 max-w-md text-base text-slate-600 sm:text-lg">
              Upload your dealer invoice, compare cover that fits how you drive, and apply online in about 10 minutes.
            </p>
            <Link to="/apply" className="fc-primary-link mt-7">
              Start application <span aria-hidden="true">→</span>
            </Link>
            <p className="mt-4 text-sm text-slate-600">Have your dealer invoice and ID ready.</p>
          </div>
          <div className="fc-hero-photo">
            <img
              src="/images/car-on-hill-road.webp"
              width="1448"
              height="1086"
              alt="A blue car on a hillside road in the Western Ghats"
              fetchPriority="high"
            />
          </div>
        </section>

        <section id="how-it-works" aria-labelledby="how-it-works-title" className="fc-overview">
          <h2 id="how-it-works-title" className="fc-section-title">How it works</h2>
          <ol className="fc-overview-list">
            {OVERVIEW.map(({ title, details }) => (
              <li key={title}>
                <h3 className="text-base font-bold text-sky-900">{title}</h3>
                <p className="mt-2 text-sm leading-relaxed text-slate-600">{details}</p>
              </li>
            ))}
          </ol>
        </section>
        <footer className="flex flex-wrap items-center justify-between gap-3 border-t border-sky-200 py-5">
          <p className="text-xs text-slate-600">Demo app with synthetic data. No real policy is issued.</p>
          <ServiceStatus />
        </footer>
      </main>
    </>
  )
}
