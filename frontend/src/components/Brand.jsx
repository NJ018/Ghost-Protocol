import { Link } from 'react-router'

export default function Brand() {
  return (
    <Link to="/" className="fc-brand">
      <span className="fc-brand-mark" aria-hidden="true">F</span>
      FirstCover
    </Link>
  )
}
