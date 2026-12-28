import { useEffect, useRef } from 'react'
import type { LiveEvent } from './types'

/** Subscribe to live WebSocket events dispatched by the app shell. */
export function useLiveEvent(handler: (event: LiveEvent) => void): void {
  const ref = useRef(handler)
  ref.current = handler
  useEffect(() => {
    const listener = (e: Event) => {
      const detail = (e as CustomEvent).detail as LiveEvent
      ref.current(detail)
    }
    window.addEventListener('cpf-event', listener)
    return () => window.removeEventListener('cpf-event', listener)
  }, [])
}

export function fmtDate(iso: string | null | undefined): string {
  if (!iso) return '—'
  const d = new Date(iso)
  if (isNaN(d.getTime())) return '—'
  return d.toLocaleString()
}

export function fmtDuration(start: string | null, end: string | null): string {
  if (!start) return '—'
  const a = new Date(start).getTime()
  const b = end ? new Date(end).getTime() : Date.now()
  const s = Math.max(0, Math.round((b - a) / 1000))
  if (s < 60) return s + 's'
  return Math.floor(s / 60) + 'm ' + (s % 60) + 's'
}

export function shortId(id: string): string {
  return id.length > 8 ? id.slice(0, 8) : id
}

export function canOperate(role: string): boolean {
  return role === 'admin' || role === 'operator'
}
