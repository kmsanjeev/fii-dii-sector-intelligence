export const BROKER_SHORT: Record<string, string> = {
  dhan: 'Dhan',
  'hdfc-sky': 'HDFC Sky',
  'zerodha-kite': 'Zerodha Kite',
  'delta-exchange': 'Delta Exchange',
  csv: 'CSV import',
}

export function brokerShort(provider: string | null | undefined): string {
  if (!provider) return 'Broker'
  return BROKER_SHORT[provider] ?? provider
}

export function brokerLetter(provider: string | null | undefined): string {
  return brokerShort(provider).slice(0, 1).toUpperCase()
}

/** Compact Indian-market currency label: ₹35.25L, ₹1.94Cr, ₹12.4K. */
export function formatInr(value: number | null | undefined): string {
  if (value == null || !Number.isFinite(value)) return '--'
  const sign = value < 0 ? '-' : ''
  const abs = Math.abs(value)
  if (abs >= 1e7) return `${sign}₹${(abs / 1e7).toFixed(2)}Cr`
  if (abs >= 1e5) return `${sign}₹${(abs / 1e5).toFixed(2)}L`
  if (abs >= 1e3) return `${sign}₹${(abs / 1e3).toFixed(1)}K`
  return `${sign}₹${abs.toFixed(0)}`
}

export function formatSignedInr(value: number | null | undefined): string {
  if (value == null || !Number.isFinite(value)) return '--'
  return `${value >= 0 ? '+' : '-'}${formatInr(Math.abs(value))}`
}
