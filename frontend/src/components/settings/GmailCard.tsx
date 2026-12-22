import { api, syncSummary } from '../../api'
import { useAction, useLoad } from '../../hooks'
import { fmtUtc, onLaptop } from '../../util'
import { useConfirm, useToast } from '../Feedback'
import Icon from '../Icon'
import { Spinner } from '../ui'

/** Your connected inboxes: connecting one, syncing it, which one sends, and disconnecting. */
export function GmailCard() {
  const toast = useToast()
  const confirm = useConfirm()
  const { data: gmail, reload: load } = useLoad(api.gmailStatus)
  const { run, isBusy } = useAction()

  // Google sends you back to the site you started on: the laptop, or Job Tracker's Tailscale address while the link
  // is on. Anywhere else (another proxy, the link just turned off) it couldn't come back to this page.
  const callbackHere = `${window.location.origin}/api/gmail/callback`
  const connect = () => {
    if (gmail && !onLaptop() && !gmail.redirect_uris.includes(callbackHere)) {
      toast.error(
        "Google can't send you back to this address. Connect from the laptop (http://localhost:8000), or open Job " +
          'Tracker through its Tailscale link (Public or Private link) and connect there.',
      )
      return
    }
    // Google's page takes over from here.
    run(async () => (window.location.href = (await api.gmailConnect()).url), 'connect')
  }
  const sync = (id: number) =>
    run(async () => {
      const r = await api.gmailSync(id)
      toast.success(syncSummary(r))
      r.errors.forEach((e) => toast.error(e))
      load()
    }, id)
  const sendFrom = (id: number) =>
    run(async () => {
      await api.gmailSetDefault(id)
      load()
    }, id)
  const disconnect = async (id: number, email: string) => {
    const ok = await confirm({
      title: `Disconnect ${email}?`,
      message: "This revokes the app's access in your Google account and deletes this inbox's synced emails here. Your applications stay.",
      confirmLabel: 'Disconnect',
      danger: true,
    })
    if (!ok) return
    run(async () => {
      await api.gmailDisconnect(id)
      load()
    }, id)
  }

  return (
    <div className="card">
      <div className="section-head">
        <h2>Gmail</h2>
        {gmail?.configured && (
          <button className="primary small" onClick={connect} disabled={isBusy('connect')}>
            <Icon name="plus" size={14} /> Connect {gmail.accounts.length ? 'another' : 'an'} inbox
          </button>
        )}
      </div>
      {gmail?.configured && !onLaptop() && gmail.redirect_uris.includes(callbackHere) && (
        <p className="muted small-text">
          Connecting from here needs <code>{callbackHere}</code> among the authorised redirect URIs of your Google Cloud
          OAuth client (once). If Google says <i>redirect_uri_mismatch</i>, add it there.
        </p>
      )}
      {!gmail ? (
        <Spinner />
      ) : !gmail.configured ? (
        <SetupSteps redirectUris={gmail.redirect_uris} />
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
                <button className="small" onClick={() => sync(a.id)} disabled={isBusy(a.id)}>
                  {isBusy(a.id) ? <Spinner /> : <Icon name="refresh" size={14} />} Sync
                </button>
              )}
              {!a.is_default_sender && (
                <button className="ghost small" onClick={() => sendFrom(a.id)}>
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
  )
}

/** What to do once in the Google Cloud console before an inbox can be connected. */
function SetupSteps({ redirectUris }: { redirectUris: string[] }) {
  return (
    <div className="info-box">
      <b>One-time setup (about 15 minutes):</b>
      <ol className="steps">
        <li>Create a Google Cloud project and enable the Gmail API.</li>
        <li>Under Google Auth Platform: set up Branding, choose Audience → External, and add the two Gmail scopes.</li>
        <li>
          Create an OAuth client (Web application) with these authorised redirect URIs:{' '}
          {redirectUris.map((u, i) => (
            <span key={u}>
              {i > 0 && ' and '}
              <code>{u}</code>
            </span>
          ))}
          .
          {redirectUris.length > 1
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
  )
}
