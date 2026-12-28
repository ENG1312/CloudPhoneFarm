import { useState } from 'react'
import type { FormEvent } from 'react'
import { api, setToken } from '../lib/api'
import type { User } from '../lib/types'
import { errMsg, Notice } from '../components/ui'

export default function LoginPage({ onLogin }: { onLogin: (user: User) => void }) {
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')

  const submit = async (e: FormEvent) => {
    e.preventDefault()
    setBusy(true)
    setError('')
    try {
      const res = await api.login(email, password)
      setToken(res.access_token)
      onLogin(res.user)
    } catch (err) {
      setError(errMsg(err))
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="login-wrap">
      <div className="card login-card">
        <div className="brand">
          <div className="brand-mark">CP</div>
          <div>
            <div className="brand-name">CloudPhoneFarm</div>
            <div className="brand-sub">Virtual Android device farm</div>
          </div>
        </div>
        <Notice text={error} kind="error" onClose={() => setError('')} />
        <form onSubmit={submit}>
          <div className="field">
            <label>Email</label>
            <input className="input" type="email" autoComplete="username" value={email} onChange={(e) => setEmail(e.target.value)} required />
          </div>
          <div className="field">
            <label>Password</label>
            <input className="input" type="password" autoComplete="current-password" value={password} onChange={(e) => setPassword(e.target.value)} required />
          </div>
          <button className="btn primary block" type="submit" disabled={busy}>{busy ? 'Signing in…' : 'Sign in'}</button>
        </form>
        <p className="small muted" style={{ marginTop: 14, marginBottom: 0 }}>
          Accounts are created by an administrator in the Team page. Sessions use signed JWTs and expire automatically.
        </p>
      </div>
    </div>
  )
}
