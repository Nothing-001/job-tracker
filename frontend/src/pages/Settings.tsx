import { useEffect, useState } from 'react'
import type { FormEvent, ReactNode } from 'react'
import { useSearchParams } from 'react-router-dom'
import { api, syncSummary, tokenStore } from '../api'
import type { AIStatus, AutofillStatus, GmailStatus, Profile, SavedAnswer, SettingsData } from '../api'
import { useAuth } from '../auth'
import { useConfirm, useToast } from '../components/Feedback'
import Icon from '../components/Icon'
import JobSearchSettings from '../components/JobSearchSettings'
import PhoneSettings from '../components/PhoneSettings'
import { Backups, Problems } from '../components/SystemStatus'
import { PageHeader, Skeleton, Spinner, Tabs } from '../components/ui'
import { useLoad } from '../hooks'
import { setTheme, storedTheme } from '../theme'
import type { ThemeChoice } from '../theme'
import { fmtUtc } from '../util'

type Tab = 'profile' | 'answers' | 'search' | 'connections' | 'account'
const TABS: { k: Tab; label: string }[] = [
  { k: 'profile', label: 'Profile' },
  { k: 'answers', label: 'Saved answers' },
  { k: 'search', label: 'Job search' },
  { k: 'connections', label: 'Connections' },
  { k: 'account', label: 'Account & security' },
]

export default function Settings() {
  const toast = useToast()
  const [params, setParams] = useSearchParams()
  const tab = (TABS.find((t) => t.k === params.get('tab'))?.k ?? 'profile') as Tab
  const { data, setData } = useLoad(api.settings)
  // Each tab's form starts from `data` when you open it, so what a form saves has to come back here. Otherwise the tab
  // would show the old values the next time, and saving it again would put them back.
  const saved = (part: Partial<SettingsData>) => setData((d) => d && { ...d, ...part })

  // Coming back from Google's consent screen.
  useEffect(() => {
    const g = params.get('gmail')
    if (!g) return
    if (g === 'connected') toast.success(`Connected ${params.get('msg') ?? 'Gmail'}. The first sync runs within a minute.`)
    else toast.error(params.get('msg') ?? 'Gmail connection failed')
    setParams({ tab: 'connections' }, { replace: true })
  }, [params, setParams, toast])

  return (
    <div className="narrow">
      <PageHeader title="Settings" />
      <Tabs tabs={TABS} value={tab} onChange={(k) => setParams({ tab: k })} />
      {!data ? (
        <Skeleton rows={4} />
      ) : tab === 'profile' ? (
        <ProfileForm initial={data.profile} onSaved={(profile) => saved({ profile })} />
      ) : tab === 'answers' ? (
        <AnswersForm initial={data.answers} onSaved={(answers) => saved({ answers })} />
      ) : tab === 'search' ? (
        <JobSearchSettings initial={data.preferences} onSaved={(preferences) => saved({ preferences })} />
      ) : tab === 'connections' ? (
        <Connections data={data} />
      ) : (
        <Account />
      )}
    </div>
  )
}

// ------------------------------------------------------------------ profile
function ProfileForm({ initial, onSaved }: { initial: Profile; onSaved: (p: Profile) => void }) {
  const toast = useToast()
  const [p, setP] = useState(initial)
  const [busy, setBusy] = useState(false)
  const text = (k: keyof Profile, labelText: string, placeholder = '', type = 'text') => (
    <label>
      {labelText}
      <input type={type} value={(p[k] as string) ?? ''} placeholder={placeholder} onChange={(e) => setP({ ...p, [k]: e.target.value })} />
    </label>
  )
  const yesNo = (k: 'work_authorized' | 'needs_sponsorship' | 'willing_to_relocate', labelText: string) => (
    <label>
      {labelText}
      <select value={p[k] === null ? '' : p[k] ? 'yes' : 'no'} onChange={(e) => setP({ ...p, [k]: e.target.value === '' ? null : e.target.value === 'yes' })}>
        <option value="">Not set: leave it to me</option>
        <option value="yes">Yes</option>
        <option value="no">No</option>
      </select>
    </label>
  )
  const submit = async (e: FormEvent) => {
    e.preventDefault()
    setBusy(true)
    try {
      const kept = await api.saveProfile(p)
      setP(kept)
      onSaved(kept)
      toast.success('Profile saved')
    } catch (err) {
      toast.error((err as Error).message)
    } finally {
      setBusy(false)
    }
  }
  return (
    <form className="card form-grid" onSubmit={submit}>
      <p className="muted span2" style={{ margin: 0 }}>
        Used to fill application forms. Fields you leave empty are left for you to fill on the form.
      </p>
      <h3>You</h3>
      {text('first_name', 'First name')}
      {text('last_name', 'Last name')}
      {text('email', 'Email for applications', '', 'email')}
      {text('phone', 'Phone', '+91 …', 'tel')}
      {text('city', 'City', 'New Delhi')}
      {text('country', 'Country')}
      <h3>Links</h3>
      {text('linkedin_url', 'LinkedIn', 'https://linkedin.com/in/…', 'url')}
      {text('github_url', 'GitHub', 'https://github.com/…', 'url')}
      {text('portfolio_url', 'Portfolio / website', 'https://…', 'url')}
      <span />
      <h3>Education</h3>
      {text('college', 'College / university')}
      {text('degree', 'Degree', 'B.E.')}
      {text('major', 'Branch / major')}
      {text('graduation_year', 'Graduation year', '2027')}
      {text('cgpa', 'CGPA')}
      <span />
      <h3>Work & availability</h3>
      {text('current_company', 'Current company', 'Leave empty if none')}
      {text('current_title', 'Current title')}
      {text('experience_years', 'Years of experience', '0')}
      {text('notice_period', 'Notice period / earliest start', 'Immediate')}
      {text('current_ctc', 'Current CTC')}
      {text('expected_ctc', 'Expected CTC')}
      <h3>Yes / no questions</h3>
      {yesNo('work_authorized', 'Authorised to work in India?')}
      {yesNo('needs_sponsorship', 'Need visa sponsorship?')}
      {yesNo('willing_to_relocate', 'Willing to relocate?')}
      {text('how_heard', '"How did you hear about us?"', 'Company website')}
      <p className="muted small-text span2" style={{ margin: 0 }}>
        <Icon name="shield" size={13} /> Gender, ethnicity, disability, date of birth and ID-number questions are never filled
        automatically.
      </p>
      <div className="actions span2">
        <button className="primary" disabled={busy}>
          {busy ? 'Saving…' : 'Save profile'}
        </button>
      </div>
    </form>
  )
}

// ------------------------------------------------------------------ answers
function AnswersForm({ initial, onSaved }: { initial: SavedAnswer[]; onSaved: (items: SavedAnswer[]) => void }) {
  const toast = useToast()
  const [items, setItems] = useState<SavedAnswer[]>(initial.length ? initial : [{ question: '', answer: '' }])
  const [busy, setBusy] = useState(false)
  const update = (i: number, k: keyof SavedAnswer, v: string) => setItems((xs) => xs.map((x, j) => (j === i ? { ...x, [k]: v } : x)))
  const save = async () => {
    setBusy(true)
    try {
      const kept = await api.saveAnswers(items.filter((x) => x.question.trim() && x.answer.trim()))
      setItems(kept)
      onSaved(kept)
      toast.success('Answers saved')
    } catch (e) {
      toast.error((e as Error).message)
    } finally {
      setBusy(false)
    }
  }
  return (
    <div className="card">
      <p className="muted" style={{ marginTop: 0 }}>
        Answers to questions that keep coming up ("Why do you want to join?", "Tell us about a project…"). When a form asks a
        similar question, autofill uses your answer. Answers you generate on an application's AI tab are used for that
        application too.
      </p>
      {items.map((a, i) => (
        <div className="answer-row" key={i}>
          <input value={a.question} placeholder="Question" onChange={(e) => update(i, 'question', e.target.value)} />
          <textarea rows={3} value={a.answer} placeholder="Your answer" onChange={(e) => update(i, 'answer', e.target.value)} />
          <button className="ghost danger small" onClick={() => setItems((xs) => xs.filter((_, j) => j !== i))} aria-label="Remove">
            <Icon name="trash" size={14} />
          </button>
        </div>
      ))}
      <div className="actions" style={{ marginTop: 12 }}>
        <button className="ghost" style={{ marginRight: 'auto' }} onClick={() => setItems((xs) => [...xs, { question: '', answer: '' }])}>
          <Icon name="plus" size={14} /> Add answer
        </button>
        <button className="primary" onClick={save} disabled={busy}>
          {busy ? 'Saving…' : 'Save answers'}
        </button>
      </div>
    </div>
  )
}

// ------------------------------------------------------------------ connections
function StatusRow({ title, ok, children, action }: { title: string; ok: boolean | null; children: ReactNode; action?: ReactNode }) {
  return (
    <div className="setting-row">
      <div>
        <div style={{ fontWeight: 600, display: 'flex', gap: 8, alignItems: 'center' }}>
          {title}
          {ok !== null && <span className={`tag ${ok ? 'st-ok' : 'st-error'}`}>{ok ? 'Ready' : 'Not set up'}</span>}
        </div>
        <div className="muted small-text">{children}</div>
      </div>
      {action}
    </div>
  )
}

function Connections({ data }: { data: SettingsData }) {
  const toast = useToast()
  const confirm = useConfirm()
  const [gmail, setGmail] = useState<GmailStatus | null>(null)
  const [ai, setAi] = useState<AIStatus | null>(null)
  const [autofill, setAutofill] = useState<AutofillStatus | null>(null)
  const [latex, setLatex] = useState<{ available: boolean; compiler: string | null } | null>(null)
  const [busy, setBusy] = useState<number | 'connect' | null>(null)

  const load = () => api.gmailStatus().then(setGmail).catch((e) => toast.error(e.message))
  useEffect(() => {
    load()
    api.aiStatus().then(setAi).catch(() => {})
    api.autofillStatus().then(setAutofill).catch(() => {})
    api.latexStatus().then(setLatex).catch(() => {})
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [])

  // Google sends you back to the site you started on: the laptop, or Job Tracker's Tailscale address while the link
  // is on. Anywhere else (another proxy, the link just turned off) it couldn't come back to this page.
  const onLaptop = ['localhost', '127.0.0.1', '[::1]'].includes(window.location.hostname)
  const callbackHere = `${window.location.origin}/api/gmail/callback`
  const connect = async () => {
    if (gmail && !onLaptop && !gmail.redirect_uris.includes(callbackHere)) {
      toast.error(
        "Google can't send you back to this address. Connect from the laptop (http://localhost:8000), or open Job " +
          'Tracker through its Tailscale link (Public or Private link) and connect there.',
      )
      return
    }
    setBusy('connect')
    try {
      window.location.href = (await api.gmailConnect()).url
    } catch (e) {
      toast.error((e as Error).message)
      setBusy(null)
    }
  }
  const sync = async (id: number) => {
    setBusy(id)
    try {
      const r = await api.gmailSync(id)
      toast.success(syncSummary(r))
      r.errors.forEach((e) => toast.error(e))
      load()
    } catch (e) {
      toast.error((e as Error).message)
    } finally {
      setBusy(null)
    }
  }
  const disconnect = async (id: number, email: string) => {
    const ok = await confirm({
      title: `Disconnect ${email}?`,
      message: "This revokes the app's access in your Google account and deletes this inbox's synced emails here. Your applications stay.",
      confirmLabel: 'Disconnect',
      danger: true,
    })
    if (!ok) return
    await api.gmailDisconnect(id).catch((e) => toast.error(e.message))
    load()
  }

  return (
    <div className="settings-grid">
      <Problems />
      <div className="card">
        <div className="section-head">
          <h2>Gmail</h2>
          {gmail?.configured && (
            <button className="primary small" onClick={connect} disabled={busy === 'connect'}>
              <Icon name="plus" size={14} /> Connect {gmail.accounts.length ? 'another' : 'an'} inbox
            </button>
          )}
        </div>
        {gmail?.configured && !onLaptop && gmail.redirect_uris.includes(callbackHere) && (
          <p className="muted small-text">
            Connecting from here needs <code>{callbackHere}</code> among the authorised redirect URIs of your Google Cloud
            OAuth client (once). If Google says <i>redirect_uri_mismatch</i>, add it there.
          </p>
        )}
        {!gmail ? (
          <Spinner />
        ) : !gmail.configured ? (
          <div className="info-box">
            <b>One-time setup (about 15 minutes):</b>
            <ol className="steps">
              <li>Create a Google Cloud project and enable the Gmail API.</li>
              <li>Under Google Auth Platform: set up Branding, choose Audience → External, and add the two Gmail scopes.</li>
              <li>
                Create an OAuth client (Web application) with these authorised redirect URIs:{' '}
                {gmail.redirect_uris.map((u, i) => (
                  <span key={u}>
                    {i > 0 && ' and '}
                    <code>{u}</code>
                  </span>
                ))}
                .
                {gmail.redirect_uris.length > 1
                  ? ' The second one lets you connect from your phone through the Tailscale link.'
                  : ' To connect from your phone too, turn on the Tailscale link and add the address this list shows then.'}
              </li>
              <li>
                Audience → <b>Publish app</b>, so Google doesn't cut the connection every 7 days. An app only you use needs no
                verification: click through the "unverified app" screen when you connect.
              </li>
              <li>Put the client ID and secret in <code>backend/.env</code> as GOOGLE_CLIENT_ID / GOOGLE_CLIENT_SECRET and restart the backend.</li>
            </ol>
            <div style={{ marginTop: 6 }}>Step-by-step instructions are in the README ("Connect Gmail").</div>
          </div>
        ) : gmail.accounts.length === 0 ? (
          <p className="muted">No inbox connected yet. Only job-related emails are read; the app can send only when you press Send.</p>
        ) : (
          gmail.accounts.map((a) => (
            <div className="setting-row" key={a.id}>
              <div className="grow">
                <div style={{ fontWeight: 600, display: 'flex', gap: 8, alignItems: 'center', flexWrap: 'wrap' }}>
                  {a.email}
                  <span className={`tag st-${a.status}`}>{a.status === 'ok' ? 'Connected' : a.status === 'reauth' ? 'Reconnect needed' : 'Error'}</span>
                  {a.is_default_sender && <span className="tag">Sends by default</span>}
                </div>
                <div className="muted small-text">
                  {a.last_synced_at ? `Last synced ${fmtUtc(a.last_synced_at)}` : 'Not synced yet'}
                  {a.last_error && a.status !== 'ok' && ` · ${a.last_error}`}
                </div>
              </div>
              <div className="head-actions">
                {a.status === 'reauth' ? (
                  <button className="primary small" onClick={connect}>
                    Reconnect
                  </button>
                ) : (
                  <button className="small" onClick={() => sync(a.id)} disabled={busy === a.id}>
                    {busy === a.id ? <Spinner /> : <Icon name="refresh" size={14} />} Sync
                  </button>
                )}
                {!a.is_default_sender && (
                  <button className="ghost small" onClick={() => api.gmailSetDefault(a.id).then(load).catch((e) => toast.error(e.message))}>
                    Send from this
                  </button>
                )}
                <button className="ghost small danger" onClick={() => disconnect(a.id, a.email)}>
                  Disconnect
                </button>
              </div>
            </div>
          ))
        )}
        {gmail?.configured && (
          <p className="hint-text" style={{ marginBottom: 0 }}>
            To stay connected: publish the Google app (Audience → Publish app) before connecting. An inbox connected while it
            was in Testing mode needs one reconnect after publishing. Syncing runs every 15 minutes while the app runs: use{' '}
            <b>Start in background.vbs</b> in the project folder to keep it running without a window. College (Google
            Workspace) accounts work only if your college admin allows outside apps.
          </p>
        )}
      </div>

      <PhoneSettings />
      <Backups />

      <div className="card">
        <h2>Other services</h2>
        <StatusRow title="AI" ok={ai ? ai.available : null}>
          {ai ? `${ai.provider === 'claude_code' ? 'Claude Code' : 'Anthropic API'} · ${ai.detail}` : 'Checking…'}
          {ai?.usage && <div className="muted small-text">{ai.usage}</div>}
        </StatusRow>
        <StatusRow title="Adzuna job search" ok={data.features.adzuna}>
          {data.features.adzuna ? 'Searching Indian job listings.' : 'Free key from developer.adzuna.com → ADZUNA_APP_ID / ADZUNA_APP_KEY in backend/.env.'}
        </StatusRow>
        <StatusRow title="Jooble job search" ok={data.features.jooble}>
          {data.features.jooble ? 'Searching Jooble India.' : 'Free India key from in.jooble.org/api/about → JOOBLE_API_KEY in backend/.env.'}
        </StatusRow>
        <StatusRow title="JSearch job search (optional)" ok={data.features.jsearch}>
          {data.features.jsearch ? 'Searching Google for Jobs, within the free 200 searches a month.' : 'Key from openwebninja.com/api/jsearch → JSEARCH_API_KEY in backend/.env.'}
        </StatusRow>
        <StatusRow title="SerpApi Google Jobs search (optional)" ok={data.features.serpapi}>
          {data.features.serpapi ? 'Searching Google Jobs, within the free 250 searches a month.' : 'Free key from serpapi.com → SERPAPI_API_KEY in backend/.env.'}
        </StatusRow>
        <StatusRow title="Form autofill" ok={autofill ? autofill.enabled && autofill.playwright_installed && autofill.is_owner : null}>
          {!autofill
            ? 'Checking…'
            : !autofill.enabled
              ? 'Turned off on this server.'
              : !autofill.is_owner
                ? 'Available to the owner account of this computer only.'
                : autofill.playwright_installed
                  ? `Opens forms in ${autofill.browser === 'msedge' ? 'Microsoft Edge' : autofill.browser}.`
                  : 'Install Playwright: .venv\\Scripts\\python -m pip install playwright'}
        </StatusRow>
        <StatusRow title="LaTeX → PDF" ok={latex ? latex.available : null}>
          {latex?.available ? `Compiling with ${latex.compiler}.` : 'Optional. Install Tectonic or MiKTeX, or upload PDFs from Overleaf.'}
        </StatusRow>
        <StatusRow title="Background checks" ok={data.features.scheduler}>
          Gmail every 15 minutes and discovery every 12 hours, while the backend is running.
        </StatusRow>
      </div>
    </div>
  )
}

// ------------------------------------------------------------------ account
function Account() {
  const toast = useToast()
  const confirm = useConfirm()
  const { logout } = useAuth()
  const [current, setCurrent] = useState('')
  const [next, setNext] = useState('')
  const [delPw, setDelPw] = useState('')
  const [theme, setThemeChoice] = useState<ThemeChoice>(storedTheme())

  const change = async (e: FormEvent) => {
    e.preventDefault()
    try {
      const { access_token } = await api.changePassword(current, next)
      tokenStore.set(access_token)
      setCurrent('')
      setNext('')
      toast.success('Password changed. Other devices have been logged out.')
    } catch (err) {
      toast.error((err as Error).message)
    }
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
    try {
      await api.deleteAccount(delPw)
      logout()
    } catch (e) {
      toast.error((e as Error).message)
    }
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
      <form className="card form-grid" onSubmit={change}>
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
          <button className="primary">Change password</button>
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
          <button className="danger-solid" onClick={remove} disabled={!delPw}>
            Delete my account
          </button>
        </div>
      </div>
    </div>
  )
}
