// Formatting helpers. Locale is en-AU: dates DD/MM/YYYY, currency AUD.

const LOCALE = 'en-AU'

export function fmtDate(iso?: string | null, opts: Intl.DateTimeFormatOptions = { day: '2-digit', month: '2-digit', year: 'numeric' }) {
  if (!iso) return '—'
  const d = iso.length === 10 ? new Date(iso + 'T00:00:00') : new Date(iso)
  return Number.isNaN(d.getTime()) ? iso : d.toLocaleDateString(LOCALE, opts)
}

export function fmtDay(iso?: string | null) {
  return fmtDate(iso, { weekday: 'short', day: 'numeric', month: 'short' })
}

export function fmtDateTime(iso?: string | null) {
  if (!iso) return '—'
  const d = new Date(iso)
  return d.toLocaleString(LOCALE, { day: '2-digit', month: '2-digit', year: 'numeric', hour: '2-digit', minute: '2-digit' })
}

export function fmtTime(iso?: string | null) {
  if (!iso) return ''
  return new Date(iso).toLocaleTimeString(LOCALE, { hour: '2-digit', minute: '2-digit' })
}

export function timeAgo(iso?: string | null) {
  if (!iso) return ''
  const s = (Date.now() - new Date(iso).getTime()) / 1000
  if (s < 45) return 'just now'
  if (s < 3600) return `${Math.round(s / 60)}m ago`
  if (s < 86400) return `${Math.round(s / 3600)}h ago`
  if (s < 86400 * 7) return `${Math.round(s / 86400)}d ago`
  return fmtDate(iso)
}

export function timeUntil(iso?: string | null) {
  if (!iso) return ''
  const s = (new Date(iso).getTime() - Date.now()) / 1000
  if (s < 0) return 'due now'
  if (s < 3600) return `in ${Math.max(1, Math.round(s / 60))}m`
  if (s < 86400) return `in ${Math.round(s / 3600)}h`
  return `in ${Math.round(s / 86400)}d`
}

const money = new Intl.NumberFormat(LOCALE, { style: 'currency', currency: 'AUD' })
const money0 = new Intl.NumberFormat(LOCALE, { style: 'currency', currency: 'AUD', maximumFractionDigits: 0 })

export function fmtMoney(n?: number | null, whole = false) {
  if (n === undefined || n === null || Number.isNaN(n)) return '—'
  return (whole ? money0 : money).format(n)
}

export function fmtPct(n?: number | null, digits = 0) {
  if (n === undefined || n === null || Number.isNaN(n)) return '—'
  return `${(n * 100).toFixed(digits)}%`
}

export function titleCase(s: string) {
  return s.replace(/[_-]+/g, ' ').replace(/\b\w/g, (c) => c.toUpperCase())
}
