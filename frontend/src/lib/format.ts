const MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec']

/** "118000.00", "INR" → "₹1,18,000.00"; "7350.5", "GBP" → "£7,350.50". */
export function formatMoney(value: string, currency: string): string {
  const amount = Number(value)
  if (!Number.isFinite(amount)) return value
  try {
    return new Intl.NumberFormat(currency === 'INR' ? 'en-IN' : 'en-US', {
      style: 'currency',
      currency,
      minimumFractionDigits: 2,
      maximumFractionDigits: 2,
    }).format(amount)
  } catch {
    return `${currency} ${amount.toFixed(2)}` // unknown currency code
  }
}

/** "2026-09-19" → "19 Sep 2026". Calendar dates have no timezone, so no Date object. */
export function formatDate(value: string): string {
  const [year, month, day] = value.slice(0, 10).split('-')
  const name = MONTHS[Number(month) - 1]
  if (!year || !day || !name) return value
  return `${Number(day)} ${name} ${year}`
}

/** ISO 8601 UTC timestamp → "19 Sep 2026, 14:05" in the viewer's timezone. */
export function formatDateTime(value: string): string {
  // A timestamp without an offset is UTC by the API contract.
  const date = new Date(/[zZ]|[+-]\d\d:?\d\d$/.test(value) ? value : `${value}Z`)
  if (Number.isNaN(date.getTime())) return value
  const time = `${String(date.getHours()).padStart(2, '0')}:${String(date.getMinutes()).padStart(2, '0')}`
  return `${date.getDate()} ${MONTHS[date.getMonth()]} ${date.getFullYear()}, ${time}`
}

// Allocation inputs are summed and compared for display only. Integer minor units
// (paise, cents) keep 0.1 + 0.2 out of it. NaN for anything that is not an amount.
export function toMinor(value: string): number {
  return /^\d+(\.\d{1,2})?$/.test(value.trim()) ? Math.round(Number(value) * 100) : NaN
}

export function fromMinor(minor: number): string {
  return (minor / 100).toFixed(2)
}
