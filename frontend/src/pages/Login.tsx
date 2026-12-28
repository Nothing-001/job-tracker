import { useState } from 'react'
import { api } from '../api'
import { useAuth } from '../auth'
import { Box } from '../components/form'
import { Brand } from '../components/ui'
import { useAction, useForm, useLoad } from '../hooks'

const FEATURES = [
  'One board for every application, round and deadline',
  'Reads your job emails and updates statuses for you',
  'Finds openings that match your resume, every day',
  'Tailors resumes, drafts answers and preps you for interviews',
  'Fills application forms; you review and submit',
]

export default function Login() {
  const { login, register } = useAuth()
  const [chosen, setChosen] = useState<'login' | 'register' | null>(null)
  const { values: v, field } = useForm({ email: '', name: '', password: '' })
  const { submit, busy, error, clearError } = useAction('inline')
  const [forgot, setForgot] = useState(false)
  // Sign-ups close once the owner's account exists (ALLOW_REGISTRATION opens them), so a public link shows no sign-up.
  const { data: options, error: unknown } = useLoad(api.authOptions, 'quiet')
  const canRegister = options?.registration_open || unknown !== null
  const mode = chosen ?? (options?.first ? 'register' : 'login') // on a new computer there's nobody to welcome back

  const enter = () => (mode === 'login' ? login(v.email, v.password) : register(v.email, v.name, v.password))

  return (
    <div className="auth-wrap">
      <section className="auth-hero">
        <Brand />
        <h1>Your whole job search, in one place.</h1>
        <ul>
          {FEATURES.map((f) => (
            <li key={f}>{f}</li>
          ))}
        </ul>
      </section>
      <section className="auth-panel">
        <Brand className="auth-brand" />
        <form className="card auth" onSubmit={submit(enter)}>
          <h2>{mode === 'login' ? 'Welcome back' : 'Create your account'}</h2>
          <p className="muted" style={{ margin: 0 }}>
            {mode === 'login' ? 'Log in to continue.' : options?.first ? 'The first account owns this copy of the app. Sign-ups close after it.' : 'Your data is kept apart from other accounts.'}
          </p>
          {mode === 'register' && <Box label="Name" {...field('name')} autoComplete="name" required />}
          <Box label="Email" type="email" {...field('email')} autoComplete="email" required autoFocus />
          <Box label="Password" type="password" {...field('password')} required
            autoComplete={mode === 'login' ? 'current-password' : 'new-password'} minLength={mode === 'register' ? 8 : undefined}
            hint={mode === 'register' && 'At least 8 characters; common passwords are refused.'} />
          {error && <div className="error">{error}</div>}
          <button className="primary" disabled={busy}>
            {busy ? 'Please wait…' : mode === 'login' ? 'Log in' : 'Create account'}
          </button>
          {(canRegister || mode === 'register') && (
            <button
              type="button"
              className="link"
              onClick={() => {
                setChosen(mode === 'login' ? 'register' : 'login')
                clearError()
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
              On the computer that runs Job Tracker, double-click <b>Reset password</b> in <code>job-tracker\scripts</code>. It
              shows your account's email and lets you choose a new password. For safety it works only on that computer.
            </div>
          )}
        </form>
      </section>
    </div>
  )
}
