import { useEffect, useState } from 'react'
import type { ReactNode } from 'react'
import { Link, Navigate, Route, Routes, useLocation } from 'react-router-dom'
import { api, getToken, setToken, wsUrl } from './lib/api'
import type { User } from './lib/types'
import LoginPage from './pages/LoginPage'
import DashboardPage from './pages/DashboardPage'
import DeviceDetailPage from './pages/DeviceDetailPage'
import GroupsPage from './pages/GroupsPage'
import AutomationsPage from './pages/AutomationsPage'
import HostsPage from './pages/HostsPage'
import UsersPage from './pages/UsersPage'
import AuditPage from './pages/AuditPage'

function Layout({ user, onLogout, children }: { user: User; onLogout: () => void; children: ReactNode }) {
  const location = useLocation()
  const items: { to: string; label: string }[] = [
    { to: '/', label: 'Devices' },
    { to: '/groups', label: 'Groups' },
    { to: '/automations', label: 'Automations' },
  ]
  if (user.role === 'admin') {
    items.push({ to: '/hosts', label: 'Hosts' }, { to: '/users', label: 'Team' }, { to: '/audit', label: 'Audit' })
  }
  return (
    <div className="app">
      <aside className="sidebar">
        <div className="brand">
          <div className="brand-mark">CP</div>
          <div>
            <div className="brand-name">CloudPhoneFarm</div>
            <div className="brand-sub">Virtual Android device farm</div>
          </div>
        </div>
        <nav className="nav">
          {items.map((n) => {
            const active = n.to === '/' ? location.pathname === '/' || location.pathname.startsWith('/devices') : location.pathname.startsWith(n.to)
            return <Link key={n.to} to={n.to} className={active ? 'active' : ''}>{n.label}</Link>
          })}
        </nav>
        <div className="sidebar-foot">
          <div className="small muted" style={{ marginBottom: 8 }}>
            {user.email}
            <div style={{ marginTop: 6 }}><span className={'badge badge-' + user.role}>{user.role}</span></div>
          </div>
          <button className="btn small" onClick={onLogout}>Sign out</button>
        </div>
      </aside>
      <main className="main">{children}</main>
    </div>
  )
}

export default function App() {
  const [user, setUser] = useState<User | null>(null)
  const [booting, setBooting] = useState(true)

  useEffect(() => {
    if (!getToken()) { setBooting(false); return }
    api.me().then(setUser).catch(() => setToken(null)).finally(() => setBooting(false))
  }, [])

  useEffect(() => {
    if (!user) return
    let ws: WebSocket | null = null
    let retry: number | undefined
    let closed = false
    const connect = () => {
      const token = getToken()
      if (!token || closed) return
      ws = new WebSocket(wsUrl('/api/v1/ws/events?token=' + encodeURIComponent(token)))
      ws.onmessage = (e: MessageEvent) => {
        try {
          const msg = JSON.parse(e.data)
          window.dispatchEvent(new CustomEvent('cpf-event', { detail: msg }))
        } catch { /* ignore malformed frames */ }
      }
      ws.onclose = () => { if (!closed) retry = window.setTimeout(connect, 3000) }
    }
    connect()
    const ping = window.setInterval(() => { if (ws && ws.readyState === WebSocket.OPEN) ws.send('ping') }, 25000)
    return () => {
      closed = true
      window.clearInterval(ping)
      if (retry) window.clearTimeout(retry)
      if (ws) ws.close()
    }
  }, [user])

  if (booting) return <div className="login-wrap"><div className="spinner" /></div>
  if (!user) {
    return (
      <Routes>
        <Route path="/login" element={<LoginPage onLogin={setUser} />} />
        <Route path="*" element={<Navigate to="/login" replace />} />
      </Routes>
    )
  }
  return (
    <Layout user={user} onLogout={() => { setToken(null); setUser(null) }}>
      <Routes>
        <Route path="/" element={<DashboardPage user={user} />} />
        <Route path="/devices/:id" element={<DeviceDetailPage user={user} />} />
        <Route path="/groups" element={<GroupsPage user={user} />} />
        <Route path="/automations" element={<AutomationsPage user={user} />} />
        <Route path="/hosts" element={<HostsPage user={user} />} />
        <Route path="/users" element={<UsersPage user={user} />} />
        <Route path="/audit" element={<AuditPage user={user} />} />
        <Route path="*" element={<Navigate to="/" replace />} />
      </Routes>
    </Layout>
  )
}
