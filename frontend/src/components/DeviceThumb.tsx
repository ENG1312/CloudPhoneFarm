import { useEffect, useState } from 'react'
import { api } from '../lib/api'
import type { Device } from '../lib/types'

/** Small auto-refreshing screenshot preview for a device card. */
export default function DeviceThumb({ device }: { device: Device }) {
  const [url, setUrl] = useState<string | null>(null)

  useEffect(() => {
    let cancelled = false
    let current: string | null = null
    let timer: number | undefined
    if (device.status !== 'running') {
      setUrl(null)
      return
    }
    const load = async () => {
      try {
        const u = await api.screenshotBlobUrl(device.id)
        if (cancelled) { URL.revokeObjectURL(u); return }
        if (current) URL.revokeObjectURL(current)
        current = u
        setUrl(u)
      } catch {
        // The device may have stopped between polls; the next event refresh will update the card.
      }
    }
    load()
    timer = window.setInterval(load, 5000)
    return () => {
      cancelled = true
      if (timer) window.clearInterval(timer)
      if (current) URL.revokeObjectURL(current)
    }
  }, [device.id, device.status])

  if (device.status !== 'running') {
    return <div className="thumb placeholder">{device.status === 'starting' ? 'Booting…' : 'No live screen'}</div>
  }
  if (!url) return <div className="thumb placeholder">Loading preview…</div>
  return <img className="thumb" src={url} alt={'Screen of ' + device.name} />
}
