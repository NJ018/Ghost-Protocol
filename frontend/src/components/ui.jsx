// Small building blocks shared by the screens, so they all look the same.

export const inputClass =
  'mt-1.5 block w-full rounded-xl border border-slate-200 bg-white/90 px-4 py-2.5 text-slate-900 shadow-sm shadow-slate-900/5 transition placeholder:text-slate-400 focus:border-sky-500 focus:outline-none focus:ring-4 focus:ring-sky-100 disabled:bg-slate-100 disabled:text-slate-500'

const buttonStyles = {
  primary:
    'bg-gradient-to-r from-sky-600 to-violet-500 text-white shadow-lg shadow-sky-600/25 hover:-translate-y-0.5 hover:shadow-xl hover:shadow-sky-600/30 disabled:hover:translate-y-0',
  secondary: 'border border-slate-200 bg-white/80 text-slate-800 shadow-sm backdrop-blur hover:border-slate-300 hover:bg-white',
  link: 'px-0 py-0 text-sky-700 hover:text-violet-600 hover:underline underline-offset-4',
}

export function Button({ variant = 'primary', busy = false, disabled, className = '', children, ...props }) {
  const padding = variant === 'link' ? '' : 'px-5 py-2.5'
  return (
    <button
      type="button"
      className={`inline-flex items-center justify-center gap-2 rounded-full font-semibold transition duration-200 active:scale-[0.98] disabled:cursor-not-allowed disabled:opacity-50 ${padding} ${buttonStyles[variant]} ${className}`}
      disabled={disabled || busy}
      {...props}
    >
      {busy && <Spinner small />}
      {children}
    </button>
  )
}

const alertStyles = {
  error: 'border-red-400 bg-red-50/80 text-red-900',
  warning: 'border-amber-400 bg-amber-50/80 text-amber-900',
  info: 'border-sky-400 bg-sky-50/80 text-sky-900',
  success: 'border-emerald-400 bg-emerald-50/80 text-emerald-900',
}

export function Alert({ tone = 'error', title, children, className = '' }) {
  return (
    <div role={tone === 'error' ? 'alert' : 'status'} className={`rounded-xl border-l-4 px-4 py-3 text-sm shadow-sm ${alertStyles[tone]} ${className}`}>
      {title && <p className="font-semibold">{title}</p>}
      {children && <div className={title ? 'mt-1' : ''}>{children}</div>}
    </div>
  )
}

export function Spinner({ small = false, label }) {
  const size = small ? 'h-4 w-4' : 'h-6 w-6'
  return (
    <span className="inline-flex items-center gap-2 text-slate-600" role="status">
      <span className={`${size} animate-spin rounded-full border-2 border-current border-t-transparent`} aria-hidden="true" />
      {label ? <span>{label}</span> : <span className="sr-only">Loading</span>}
    </span>
  )
}

export function Card({ className = '', children }) {
  return (
    <section
      className={`fc-card rounded-2xl border border-white/60 bg-white/80 p-5 shadow-xl shadow-slate-900/5 ring-1 ring-slate-900/5 backdrop-blur-xl sm:p-8 ${className}`}
    >
      {children}
    </section>
  )
}

export function PageHeading({ title, children }) {
  return (
    <header className="mb-8">
      <h1 className="bg-gradient-to-r from-slate-900 via-sky-800 to-violet-700 bg-clip-text text-3xl font-bold tracking-tight text-transparent sm:text-4xl">
        {title}
      </h1>
      {children && <p className="mt-2 max-w-2xl text-base text-slate-600 sm:text-lg">{children}</p>}
    </header>
  )
}

// A group of radio buttons for one question. options: [{ value, label }]
export function Choice({ legend, hint, name, options, value, onChange, required = false }) {
  return (
    <fieldset>
      <legend className="text-sm font-medium text-slate-800">{legend}</legend>
      {hint && <p className="text-sm text-slate-500">{hint}</p>}
      <div className="mt-2 flex flex-wrap gap-2">
        {options.map((option) => (
          <label
            key={String(option.value)}
            className={`cursor-pointer rounded-full border px-4 py-2 text-sm font-medium transition has-[:focus-visible]:ring-4 has-[:focus-visible]:ring-sky-100 ${
              value === option.value
                ? 'border-transparent bg-gradient-to-r from-sky-600 to-violet-500 text-white shadow-md shadow-sky-600/25'
                : 'border-slate-200 bg-white/80 text-slate-700 hover:border-sky-300 hover:bg-white'
            }`}
          >
            <input
              type="radio"
              className="sr-only"
              name={name}
              checked={value === option.value}
              onChange={() => onChange(option.value)}
              required={required}
            />
            {option.label}
          </label>
        ))}
      </div>
    </fieldset>
  )
}
