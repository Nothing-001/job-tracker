import { useEffect, useState } from 'react'
import type { FormEvent } from 'react'
import { api } from '../api'
import { useAuth } from '../auth'
import Icon from '../components/Icon'

const FEATURES = [
  ['board', 'One board for every application, round and deadline'],
  ['inbox', 'Reads your job emails and updates statuses for you'],
  ['compass', 'Finds openings that match your resume, every day'],
  ['sparkle', 'Tailors resumes, drafts answers and preps you for interviews'],
  ['bolt', 'Fills application forms; you review and submit'],
]

export default function Login() {
  const { login, register } = useAuth()
  const [mode, setMode] = useState<'login' | 'register'>('login')
  const [email, setEmail] = useState('')
  const [name, setName] = useState('')
  const [password, setPassword] = useState('')
  const [error, setError] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  const [forgot, setForgot] = useState(false)
  // Sign-ups close once the owner's account exists (ALLOW_REGISTRATION opens them), so a public link shows no sign-up.
  const [canRegister, setCanRegister] = useState(false)

  useEffect(() => {
    api.authOptions().then((o) => setCanRegister(o.registration_open)).catch(() => setCanRegister(true))
  }, [])

  const submit = async (e: FormEvent) => {
    e.preventDefault()
    setError(null)
    setBusy(true)
    try {
      if (mode === 'login') await login(email, password)
      else await register(email, name, password)
    } catch (err) {
      setError((err as Error).message)
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="auth-wrap">
      <section className="auth-hero">
        <div className="brand" style={{ padding: 0 }}>
          <span className="logo" aria-hidden="true">J</span>
          <span>Job Tracker</span>
        </div>
        <h1>Your whole job search, in one place.</h1>
        <ul>
          {FEATURES.map(([icon, text]) => (
            <li key={text}>
              <Icon name={icon} />
              <span>{text}</span>
            </li>
          ))}
        </ul>
      </section>
      <section className="auth-panel">
        <div className="brand auth-brand">
          <span className="logo" aria-hidden="true">J</span>
          <span>Job Tracker</span>
        </div>
        <form className="card auth" onSubmit={submit}>
          <h2>{mode === 'login' ? 'Welcome back' : 'Create your account'}</h2>
          <p className="muted" style={{ margin: 0 }}>
            {mode === 'login' ? 'Log in to continue.' : 'The first account on this computer becomes its owner.'}
          </p>
          {mode === 'register' && (
            <label>
              Name
              <input value={name} onChange={(e) => setName(e.target.value)} autoComplete="name" required />
            </label>
          )}
          <label>
            Email
            <input type="email" value={email} onChange={(e) => setEmail(e.target.value)} autoComplete="email" required autoFocus />
          </label>
          <label>
            Password
            <input
              type="password"
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              autoComplete={mode === 'login' ? 'current-password' : 'new-password'}
              minLength={mode === 'register' ? 8 : undefined}
              required
            />
            {mode === 'register' && <span className="hint-text">At least 8 characters; common passwords are refused.</span>}
          </label>
          {error && <div className="error">{error}</div>}
          <button className="primary" disabled={busy}>
            {busy ? 'Please wait…' : mode === 'login' ? 'Log in' : 'Create account'}
          </button>
          {(canRegister || mode === 'register') && (
            <button
              type="button"
              className="link"
              onClick={() => {
                setMode(mode === 'login' ? 'register' : 'login')
                setError(null)
              }}
            >
              {mode === 'login' ? 'New here? Create an account' : 'Have an account? Log in'}
            </button>
          )}
          {mode === 'login' && (
            <button type="button" className="link small-text" onClick={() => setForgot(!forgot)} aria-expanded={forgot}>
              Forgot your email or password?
            </button>
          )}
          {mode === 'login' && forgot && (
            <div className="info-box">
              On the computer that runs Job Tracker, double-click <b>Reset password</b> in the <code>job-tracker</code> folder. It
              shows your account's email and lets you choose a new password. For safety it works only on that computer.
            </div>
          )}
        </form>
      </section>
    </div>
  )
}
