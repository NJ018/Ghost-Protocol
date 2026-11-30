import { rupees } from '../labels'

// Every line of a price from insurance_core.pricing.price(), then net, GST and total.
export default function PriceBreakdown({ breakdown }) {
  return (
    <div className="text-sm">
      <p className="text-slate-600">
        Insured value (IDV): <span className="font-medium text-slate-900">{rupees(breakdown.idv)}</span>
      </p>
      <dl className="mt-2 divide-y divide-slate-100">
        {breakdown.lines.map((line) => (
          <div key={line.code} className="flex justify-between gap-4 py-1">
            <dt className="text-slate-600">{line.label.replace(/\bRs (?=\d)/, '₹')}</dt>
            <dd className={line.amount < 0 ? 'text-emerald-700' : 'text-slate-900'}>{rupees(line.amount)}</dd>
          </div>
        ))}
        <div className="flex justify-between gap-4 py-1">
          <dt className="text-slate-600">Net premium</dt>
          <dd className="text-slate-900">{rupees(breakdown.net)}</dd>
        </div>
        <div className="flex justify-between gap-4 py-1">
          <dt className="text-slate-600">GST (18%)</dt>
          <dd className="text-slate-900">{rupees(breakdown.gst)}</dd>
        </div>
        <div className="flex justify-between gap-4 py-1 font-semibold">
          <dt>Total</dt>
          <dd>{rupees(breakdown.total)}</dd>
        </div>
      </dl>
    </div>
  )
}
