import { useState } from 'react'
import { api, tokenStore } from '../../api'
import { useAuth } from '../../auth'
import { useAction } from '../../hooks'
import { setTheme, storedTheme } from '../../theme'
import type { ThemeChoice } from '../../theme'
import { useConfirm, useToast } from '../Feedback'
import Icon from '../Icon'

export function Account() {
  const toast = useToast()
  const confirm = useConfirm()
  const { logout } = useAuth()
  const [current, setCurrent] = useState('')
  const [next, setNext] = useState('')
  const [delPw, setDelPw] = useState('')
  const [theme, setThemeChoice] = useState<ThemeChoice>(storedTheme())
  const { run, submit, busy } = useAction()

  const change = async () => {
    const { access_token } = await api.changePassword(current, next)
    tokenStore.set(access_token)
    setCurrent('')
    setNext('')
    toast.success('Password changed. Other devices have been logged out.')
  }
  const everywhere = async () => {
    if (!(await confirm({ title: 'Log out everywhere?', message: 'Every browser, including this one, will need to log in again.', confirmLabel: 'Log out everywhere' }))) return
    await api.logoutAll().catch(() => {})
    logout()
  }
  const remove = async () => {
    const ok = await confirm({
      title: 'Delete your account?',
      message: 'This permanently deletes your applications, resumes, emails, contacts and uploaded PDFs. It cannot be undone.',
      confirmLabel: 'Delete everything',
      danger: true,
    })
    if (!ok) return
    run(async () => {
      await api.deleteAccount(delPw)
      logout()
    })
  }

  return (
    <div className="settings-grid">
      <div className="card">
        <h2>Appearance</h2>
        <div className="seg-control">
          {(['light', 'dark', 'system'] as ThemeChoice[]).map((t) => (
            <button
              key={t}
              className={theme === t ? 'on' : ''}
              onClick={() => {
                setTheme(t)
                setThemeChoice(t)
              }}
            >
              <Icon name={t === 'light' ? 'sun' : t === 'dark' ? 'moon' : 'settings'} size={14} /> {t[0].toUpperCase() + t.slice(1)}
            </button>
          ))}
        </div>
      </div>
      <form className="card form-grid" onSubmit={submit(change)}>
        <h2 className="span2" style={{ margin: 0 }}>
          Change password
        </h2>
        <label>
          Current password
          <input type="password" value={current} onChange={(e) => setCurrent(e.target.value)} autoComplete="current-password" required />
        </label>
        <label>
          New password
          <input type="password" value={next} onChange={(e) => setNext(e.target.value)} autoComplete="new-password" minLength={8} required />
        </label>
        <div className="actions span2">
          <button className="ghost" type="button" style={{ marginRight: 'auto' }} onClick={everywhere}>
            Log out everywhere
          </button>
          <button className="primary" disabled={busy}>
            Change password
          </button>
        </div>
      </form>
      <div className="card danger-zone">
        <h2>Delete account</h2>
        <p className="muted" style={{ marginTop: 0 }}>
          Removes everything stored for this account. Connected Gmail access is deleted here; you can also revoke it at
          myaccount.google.com → Security.
        </p>
        <div className="row wrap">
          <input type="password" placeholder="Your password" value={delPw} onChange={(e) => setDelPw(e.target.value)} style={{ maxWidth: 260 }} />
          <button className="danger-solid" onClick={remove} disabled={!delPw || busy}>
            Delete my account
          </button>
        </div>
      </div>
    </div>
  )
}
