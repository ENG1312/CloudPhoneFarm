import type { ReactNode } from 'react'

export function StatusBadge({ status }: { status: string }) {
  return <span className={'badge badge-' + status}>{status}</span>
}

export function Modal({ title, onClose, children, wide }: { title: string; onClose: () => void; children: ReactNode; wide?: boolean }) {
  return (
    <div className="modal-overlay" onMouseDown={(e) => { if (e.target === e.currentTarget) onClose() }}>
      <div className={'modal' + (wide ? ' wide' : '')}>
        <div className="modal-head">
          <h2 style={{ margin: 0, fontSize: 17 }}>{title}</h2>
          <button className="btn ghost small" onClick={onClose}>Close</button>
        </div>
        {children}
      </div>
    </div>
  )
}

export function Notice({ text, kind, onClose }: { text: string; kind?: 'error' | 'ok' | ''; onClose?: () => void }) {
  if (!text) return null
  return (
    <div className={'notice ' + (kind || '')}>
      <span style={{ wordBreak: 'break-word' }}>{text}</span>
      {onClose && <button className="btn ghost small" onClick={onClose}>Dismiss</button>}
    </div>
  )
}

export function Loading() {
  return <div className="empty"><div className="spinner" style={{ margin: '0 auto 8px' }} />Loading…</div>
}

export function Empty({ text }: { text: string }) {
  return <div className="empty">{text}</div>
}

export function errMsg(e: unknown): string {
  return e instanceof Error ? e.message : String(e)
}
