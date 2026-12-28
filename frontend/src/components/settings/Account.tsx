import { useState } from 'react'
import { api, tokenStore } from '../../api'
import { useAuth } from '../../auth'
import { useAction, useForm } from '../../hooks'
import { setTheme, storedTheme } from '../../theme'
import type { ThemeChoice } from '../../theme'
import { useToast } from '../Feedback'
import { Box, FormEnd } from '../form'
import Icon from '../Icon'

const THEMES = [['light', 'sun', 'Light'], ['dark', 'moon', 'Dark'], ['system', 'settings', 'System']] as const

export function Account() {
  const toast = useToast()
  const { logout } = useAuth()
  const { values, set, field } = useForm({ current: '', next: '', mine: '' })
  const [theme, setThemeChoice] = useState<ThemeChoice>(storedTheme())
  const { runIf, submit, busy } = useAction()

  const change = async () => {
    const { access_token } = await api.changePassword(values.current, values.next)
    tokenStore.set(access_token)
    set({ current: '', next: '' })
    toast.success('Password changed. Other devices have been logged out.')
  }
  const everywhere = () =>
    runIf(
      { title: 'Log out everywhere?', message: 'Every browser, including this one, will need to log in again.', yes: 'Log out everywhere' },
      async () => {
        await api.logoutAll().catch(() => {})
        logout()
      },
    )
  const remove = () =>
    runIf(
      {
        title: 'Delete your account?',
        message: 'This permanently deletes your applications, resumes, emails, contacts and uploaded PDFs. It cannot be undone.',
        yes: 'Delete everything',
        danger: true,
      },
      async () => {
        await api.deleteAccount(values.mine)
        logout()
      },
    )

  return (
    <div className="settings-grid">
      <div className="card">
        <h2>Appearance</h2>
        <div className="seg-control">
          {THEMES.map(([t, icon, name]) => (
            <button
              key={t}
              className={theme === t ? 'on' : ''}
              onClick={() => {
                setTheme(t)
                setThemeChoice(t)
              }}
            >
              <Icon name={icon} size={14} /> {name}
            </button>
          ))}
        </div>
      </div>
      <form className="card form-grid" onSubmit={submit(change)}>
        <h2 className="span2" style={{ margin: 0 }}>
          Change password
        </h2>
        <Box label="Current password" type="password" {...field('current')} autoComplete="current-password" required />
        <Box label="New password" type="password" {...field('next')} autoComplete="new-password" minLength={8} required />
        <FormEnd busy={busy} save="Change password" saving="Change password">
          <button className="ghost" type="button" style={{ marginRight: 'auto' }} onClick={everywhere}>
            Log out everywhere
          </button>
        </FormEnd>
      </form>
      <div className="card danger-zone">
        <h2>Delete account</h2>
        <p className="muted" style={{ marginTop: 0 }}>
          Removes everything stored for this account, its Gmail sign-ins included. To end the app's access at Google as well, use
          myaccount.google.com → Security.
        </p>
        <div className="row wrap">
          <input type="password" placeholder="Your password" {...field('mine')} style={{ maxWidth: 260 }} />
          <button className="danger-solid" onClick={remove} disabled={!values.mine || busy}>
            Delete my account
          </button>
        </div>
      </div>
    </div>
  )
}
