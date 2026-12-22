// Writing an email: by hand or with the AI, saved as a draft, and sent only when you press Send and confirm.
import { useState } from 'react'
import type { FormEvent } from 'react'
import { api, label } from '../../api'
import type { Application, Contact, Draft, DraftCreate, GmailAccount } from '../../api'
import { useAction } from '../../hooks'
import { useConfirm, useToast } from '../Feedback'
import Icon from '../Icon'
import Modal from '../Modal'
import { Spinner } from '../ui'

export type ComposeSeed = DraftCreate & { draft?: Draft }

export function ComposeModal({
  seed, accounts, apps, contacts, onClose, onChanged,
}: {
  seed: ComposeSeed
  accounts: GmailAccount[]
  apps: Application[]
  contacts: Contact[]
  onClose: () => void
  onChanged: (sent: boolean) => void
}) {
  const toast = useToast()
  const confirm = useConfirm()
  const d0 = seed.draft
  const contact0 = contacts.find((c) => c.id === (d0?.contact_id ?? seed.contact_id))
  const [draft, setDraft] = useState<Draft | undefined>(d0)
  const [kind, setKind] = useState(d0?.kind ?? seed.kind ?? 'custom')
  const [to, setTo] = useState(d0?.to_email ?? contact0?.email ?? '')
  const [toName, setToName] = useState(d0?.to_name ?? contact0?.name ?? '')
  const [subject, setSubject] = useState(d0?.subject ?? '')
  const [body, setBody] = useState(d0?.body ?? '')
  const [appId, setAppId] = useState<number | null>(d0?.application_id ?? seed.application_id ?? null)
  const [chosenAccount, setAccountId] = useState<number | null>(d0?.account_id ?? null)
  // Accounts may still be loading when the composer opens from a link: fall back to the default sender.
  const accountId = chosenAccount ?? accounts.find((a) => a.is_default_sender)?.id ?? accounts[0]?.id ?? null
  const [instructions, setInstructions] = useState('')
  const { run, busy, isBusy } = useAction()
  const replyTo = d0?.reply_to_email_id ?? seed.reply_to_email_id ?? null
  const isReply = !!replyTo

  const base = (): DraftCreate => ({
    kind, to_email: to || null, to_name: toName || null, application_id: appId, account_id: accountId,
    contact_id: d0?.contact_id ?? seed.contact_id ?? null, reply_to_email_id: replyTo,
  })

  const generate = () =>
    run(async () => {
      const fresh = await api.createDraft({ ...base(), generate: true, instructions: instructions || null })
      if (draft) await api.deleteDraft(draft.id).catch(() => {})
      setDraft(fresh)
      setTo(fresh.to_email)
      setToName(fresh.to_name ?? '')
      setSubject(fresh.subject)
      setBody(fresh.body)
      onChanged(false)
    }, 'ai')

  const save = async (): Promise<Draft> => {
    const d = draft
      ? await api.updateDraft(draft.id, { to_email: to, to_name: toName || null, subject, body, account_id: accountId })
      : await api.createDraft({ ...base(), subject, body })
    setDraft(d)
    onChanged(false)
    return d
  }

  const sendNow = async () => {
    const from = accounts.find((a) => a.id === accountId)?.email
    if (!from) return toast.error('Connect a Gmail account first (Settings → Connections).')
    const ok = await confirm({
      title: 'Send this email?',
      message: (
        <>
          From <b>{from}</b> to <b>{toName ? `${toName} <${to}>` : to}</b>: “{subject}”. Check for any [bracketed] placeholders first.
        </>
      ),
      confirmLabel: 'Send',
    })
    if (!ok) return
    run(async () => {
      await api.sendDraft((await save()).id)
      toast.success(`Sent to ${to}`)
      onChanged(true)
    }, 'send')
  }

  const submit = (e: FormEvent) => {
    e.preventDefault()
    run(async () => {
      await save()
      toast.success('Draft saved')
    }, 'save')
  }
  const remove = async (d: Draft) => {
    if (!(await confirm({ title: 'Delete this draft?', confirmLabel: 'Delete', danger: true }))) return
    run(async () => {
      await api.deleteDraft(d.id)
      onChanged(false)
      onClose()
    }, 'delete')
  }

  const placeholders = /\[[^\]]{2,40}\]/.test(body)
  return (
    <Modal title={isReply ? 'Reply' : draft ? 'Edit draft' : 'New email'} onClose={onClose}>
      <form className="form-grid" onSubmit={submit}>
        <label>
          Type
          <select value={kind} onChange={(e) => setKind(e.target.value)} disabled={isReply}>
            {['custom', 'follow_up', 'thank_you', 'referral_request', 'reply'].map((k) => (
              <option key={k} value={k}>
                {label(k)}
              </option>
            ))}
          </select>
        </label>
        <label>
          About application
          <select value={appId ?? ''} onChange={(e) => setAppId(e.target.value ? Number(e.target.value) : null)}>
            <option value="">— None —</option>
            {apps.map((a) => (
              <option key={a.id} value={a.id}>
                {a.company} — {a.role}
              </option>
            ))}
          </select>
        </label>
        <label>
          To (email)
          <input type="email" value={to} onChange={(e) => setTo(e.target.value)} placeholder={isReply ? 'Filled from the email' : 'name@company.com'} />
        </label>
        <label>
          To (name)
          <input value={toName} onChange={(e) => setToName(e.target.value)} />
        </label>
        <label className="span2">
          From
          <select value={accountId ?? ''} onChange={(e) => setAccountId(e.target.value ? Number(e.target.value) : null)}>
            {accounts.length === 0 && <option value="">No Gmail connected</option>}
            {accounts.map((a) => (
              <option key={a.id} value={a.id}>
                {a.email}
                {a.status !== 'ok' ? ' (needs reconnecting)' : ''}
              </option>
            ))}
          </select>
        </label>
        <div className="span2 info-box" style={{ display: 'flex', gap: 10, alignItems: 'flex-end', flexWrap: 'wrap' }}>
          <label className="grow" style={{ color: 'inherit' }}>
            Anything the AI should mention? (optional)
            <input value={instructions} onChange={(e) => setInstructions(e.target.value)} placeholder="e.g. mention my RL project; keep it to 3 lines" />
          </label>
          <button type="button" className="primary" onClick={generate} disabled={busy || (!to && !isReply && !seed.contact_id)}>
            {isBusy('ai') ? <Spinner /> : <Icon name="sparkle" />} {draft ? 'Rewrite with AI' : 'Write with AI'}
          </button>
        </div>
        <label className="span2">
          Subject
          <input value={subject} onChange={(e) => setSubject(e.target.value)} required />
        </label>
        <label className="span2">
          Message
          <textarea rows={10} value={body} onChange={(e) => setBody(e.target.value)} required />
        </label>
        {placeholders && <div className="warn-box span2">Fill in the [bracketed] placeholders before sending.</div>}
        <div className="actions span2">
          {draft && (
            <button
              type="button"
              className="ghost danger"
              style={{ marginRight: 'auto' }}
              onClick={() => remove(draft)}
            >
              Delete draft
            </button>
          )}
          <button type="button" className="ghost" onClick={onClose}>
            Close
          </button>
          <button disabled={busy || !subject || !body || !to}>{isBusy('save') ? 'Saving…' : 'Save draft'}</button>
          <button type="button" className="primary" onClick={sendNow} disabled={busy || !subject || !body || !to || placeholders}>
            {isBusy('send') ? <Spinner /> : <Icon name="send" />} Send
          </button>
        </div>
      </form>
    </Modal>
  )
}
