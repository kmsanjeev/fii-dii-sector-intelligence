import { useState } from 'react'
import { brokerLetter } from '../format'

const BROKER_LOGO_FILES: Record<string, string> = {
  'angel-one': 'angel-one.png',
  dhan: 'dhan.png',
  'delta-exchange': 'delta-exchange.png',
  groww: 'groww.png',
  'hdfc-sky': 'hdfc-sky.png',
  'icici-securities': 'icici-securities.png',
  indmoney: 'indmoney.png',
  'kotak-neo': 'kotak-neo.png',
  'motilal-oswal': 'motilal-oswal.png',
  'paytm-money': 'paytm-money.png',
  sbicap: 'sbicap.jpg',
  upstox: 'upstox.png',
  'zerodha-kite': 'zerodha-kite.png',
}

const BROKER_ALIASES: Record<string, string> = {
  hdfc: 'hdfc-sky',
  hdfcsec: 'hdfc-sky',
  zerodha: 'zerodha-kite',
  kite: 'zerodha-kite',
  kotak: 'kotak-neo',
  motilal: 'motilal-oswal',
  'sbicap-securities': 'sbicap',
  delta: 'delta-exchange',
  deltaex: 'delta-exchange',
}

export function BrokerLogo({
  provider,
  size = 16,
  style,
}: {
  provider?: string | null
  size?: number
  style?: React.CSSProperties
}) {
  const [failed, setFailed] = useState(false)
  const raw = String(provider || '').trim().toLowerCase()
  const key = BROKER_ALIASES[raw] ?? raw
  const file = BROKER_LOGO_FILES[key]
  if (file && !failed) {
    return (
      <img
        src={`/broker-logos/${file}`}
        alt=""
        width={size}
        height={size}
        onError={() => setFailed(true)}
        style={{
          width: size, height: size, objectFit: 'contain', flexShrink: 0,
          borderRadius: 3, background: '#FFFFFF', padding: 1, boxSizing: 'border-box',
          ...style,
        }}
      />
    )
  }
  return (
    <span
      aria-hidden="true"
      style={{
        display: 'inline-flex', alignItems: 'center', justifyContent: 'center',
        width: size, height: size, borderRadius: 3, flexShrink: 0,
        background: '#1E293B', color: '#93C5FD',
        fontSize: Math.max(8, Math.round(size * 0.55)), fontWeight: 800,
        ...style,
      }}
    >
      {brokerLetter(provider)}
    </span>
  )
}
