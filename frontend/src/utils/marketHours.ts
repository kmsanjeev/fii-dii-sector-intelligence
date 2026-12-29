import { useEffect, useState } from 'react'

const IST_OFFSET_MS = 330 * 60_000

function istDayAndMinutes(now: Date): { day: number; minutes: number } {
  // IST is UTC+05:30 with no DST; shift epoch and read UTC fields.
  const ist = new Date(now.getTime() + IST_OFFSET_MS)
  return {
    day: ist.getUTCDay(),
    minutes: ist.getUTCHours() * 60 + ist.getUTCMinutes(),
  }
}

export function isEquityMarketOpen(now: Date = new Date()): boolean {
  const { day, minutes } = istDayAndMinutes(now)
  return day >= 1 && day <= 5 && minutes >= 9 * 60 && minutes <= 15 * 60 + 45
}

/** Normal NSE cash session used by the live index marquee (09:15-15:30 IST). */
export function isNseLiveSessionOpen(now: Date = new Date()): boolean {
  const { day, minutes } = istDayAndMinutes(now)
  return day >= 1 && day <= 5 && minutes >= 9 * 60 + 15 && minutes <= 15 * 60 + 30
}

export function useEquityMarketOpen(): boolean {
  const [open, setOpen] = useState(() => isEquityMarketOpen())
  useEffect(() => {
    const timer = window.setInterval(() => setOpen(isEquityMarketOpen()), 30_000)
    return () => window.clearInterval(timer)
  }, [])
  return open
}

export function useNseLiveSessionOpen(): boolean {
  const [open, setOpen] = useState(() => isNseLiveSessionOpen())
  useEffect(() => {
    const timer = window.setInterval(() => setOpen(isNseLiveSessionOpen()), 30_000)
    return () => window.clearInterval(timer)
  }, [])
  return open
}
