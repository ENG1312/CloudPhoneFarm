import { useEffect, useRef, useState } from 'react'
import type { PointerEvent } from 'react'
import { getToken, wsUrl } from '../lib/api'
import type { Device } from '../lib/types'

/** Live screen stream over WebSocket (binary PNG frames) with click/swipe mapping. */
export default function DeviceStream({ device, interactive, onTap, onSwipe }: {
  device: Device
  interactive: boolean
  onTap: (x: number, y: number) => void
  onSwipe: (x1: number, y1: number, x2: number, y2: number) => void
}) {
  const imgRef = useRef<HTMLImageElement | null>(null)
  const pressRef = useRef<{ x: number; y: number } | null>(null)
  const [frameUrl, setFrameUrl] = useState<string | null>(null)
  const [info, setInfo] = useState('')
  const [connected, setConnected] = useState(false)

  useEffect(() => {
    let closed = false
    let ws: WebSocket | null = null
    let currentUrl: string | null = null
    let retry: number | undefined
    setFrameUrl(null)
    setInfo('')
    setConnected(false)

    const connect = () => {
      const token = getToken()
      if (!token || closed) return
      ws = new WebSocket(wsUrl('/api/v1/ws/devices/' + encodeURIComponent(device.id) + '/screen?token=' + encodeURIComponent(token)))
      ws.binaryType = 'blob'
      ws.onopen = () => setConnected(true)
      ws.onmessage = (ev: MessageEvent) => {
        if (typeof ev.data === 'string') {
          try {
            const m = JSON.parse(ev.data)
            setInfo(m.message || m.error || '')
          } catch { setInfo(ev.data) }
          return
        }
        const blob = ev.data as Blob
        const u = URL.createObjectURL(blob)
        if (currentUrl) URL.revokeObjectURL(currentUrl)
        currentUrl = u
        setFrameUrl(u)
        setInfo('')
      }
      ws.onclose = () => {
        setConnected(false)
        if (!closed) retry = window.setTimeout(connect, 2500)
      }
    }
    connect()
    return () => {
      closed = true
      if (retry) window.clearTimeout(retry)
      if (ws) ws.close()
      if (currentUrl) URL.revokeObjectURL(currentUrl)
    }
  }, [device.id])

  const toDeviceCoords = (e: PointerEvent<HTMLImageElement>) => {
    const img = imgRef.current
    if (!img) return null
    const rect = img.getBoundingClientRect()
    const nw = img.naturalWidth || 1
    const nh = img.naturalHeight || 1
    if (rect.width === 0 || rect.height === 0) return null
    return {
      x: Math.round((e.clientX - rect.left) * (nw / rect.width)),
      y: Math.round((e.clientY - rect.top) * (nh / rect.height)),
    }
  }

  const onPointerDown = (e: PointerEvent<HTMLImageElement>) => {
    if (!interactive) return
    const p = toDeviceCoords(e)
    if (p) pressRef.current = p
  }

  const onPointerUp = (e: PointerEvent<HTMLImageElement>) => {
    if (!interactive || !pressRef.current) return
    const start = pressRef.current
    pressRef.current = null
    const p = toDeviceCoords(e)
    if (!p) return
    const dist = Math.hypot(p.x - start.x, p.y - start.y)
    if (dist < 14) onTap(start.x, start.y)
    else onSwipe(start.x, start.y, p.x, p.y)
  }

  return (
    <div className="stream-wrap">
      <img
        ref={imgRef}
        className="stream-img"
        src={frameUrl || undefined}
        alt={'Live screen of ' + device.name}
        draggable={false}
        onPointerDown={onPointerDown}
        onPointerUp={onPointerUp}
        onContextMenu={(e) => e.preventDefault()}
        style={{ cursor: interactive ? 'crosshair' : 'default', visibility: frameUrl ? 'visible' : 'hidden' }}
      />
      {!frameUrl && (
        <div className="stream-placeholder">
          <div>{device.status === 'running' ? (connected ? 'Waiting for the first frame…' : 'Connecting to the screen stream…') : 'Device is ' + device.status}</div>
          {info && <div className="small muted">{info}</div>}
        </div>
      )}
    </div>
  )
}
