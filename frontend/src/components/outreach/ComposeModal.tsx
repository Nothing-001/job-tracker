// Writing an email: by hand or with the AI, saved as a draft, and sent only when you press Send and confirm.
import { useState } from 'react'
import { api } from '../../api'
import type { Application, Contact, Draft, DraftCreate, GmailAccount } from '../../api'
import { idOrNull, useAction, useForm } from '../../hooks'
import { useToast } from '../Feedback'
import { Box, Choice } from '../form'
import Icon from '../Icon'
import Modal from '../Modal'
import { Spinner } from '../ui'

export type ComposeSeed = DraftCreate & { draft?: Draft }

const KINDS = ['custom', 'follow_up', 'thank_you', 'referral_request', 'reply']

interface Props {
  seed: ComposeSeed
  accounts: GmailAccount[]
  apps: Application[]
  contacts: Contact[]
  onClose: () => void
  onChanged: (sent: boolean) => void
}

export function ComposeModal({ seed, accounts, apps, contacts, onClose, onChanged }: Props) {
  const toast = useToast()
  const [draft, setDraft] = useState(seed.draft)
  const from = { ...seed, ...seed.draft } // what it starts from: the draft that was opened, or what the link or button said
  const replyTo = from.reply_to_email_id ?? null
  const { values, set, field } = useForm({
    kind: from.kind ?? 'custom',
    application_id: from.application_id ?? null,
    account_id: from.account_id ?? null,
    to_email: from.to_email ?? null,
    to_name: from.to_name ?? null,
    subject: from.subject ?? '',
    body: from.body ?? '',
  })
  const [instructions, setInstructions] = useState('')
  const { run, runIf, submit, busy, isBusy } = useAction()
  // Until you choose: the contact's address, and the default sender. Both may still be loading when a link opens this.
  const contact = contacts.find((c) => c.id === from.contact_id)
  const v = { ...values, to_email: values.to_email ?? contact?.email ?? '', to_name: values.to_name ?? contact?.name ?? '' }
  const account = accounts.find((a) => a.id === v.account_id) ?? accounts.find((a) => a.is_default_sender) ?? accounts[0]

  const text = { subject: v.subject, body: v.body }
  const base = (): DraftCreate => ({
    kind: v.kind, to_email: v.to_email || null, to_name: v.to_name || null, application_id: v.application_id,
    account_id: account?.id ?? null, contact_id: from.contact_id ?? null, reply_to_email_id: replyTo,
  })

  const generate = () =>
    run(async () => {
      const fresh = await api.createDraft({ ...base(), generate: true, instructions: instructions || null })
      if (draft) await api.deleteDraft(draft.id).catch(() => {})
      setDraft(fresh)
      set({ to_email: fresh.to_email, to_name: fresh.to_name ?? '', subject: fresh.subject, body: fresh.body })
      onChanged(false)
    }, 'ai')

  const save = async (): Promise<Draft> => {
    const saved = draft
      ? await api.updateDraft(draft.id, { ...text, to_email: v.to_email, to_name: v.to_name || null, account_id: account?.id ?? null })
      : await api.createDraft({ ...base(), ...text })
    setDraft(saved)
    onChanged(false)
    return saved
  }
  const saveDraft = async () => {
    await save()
    toast.success('Draft saved')
  }

  const sendNow = () => {
    if (!account) return toast.error('Connect a Gmail account first (Settings → Connections).')
    const to = v.to_name ? `${v.to_name} <${v.to_email}>` : v.to_email
    runIf(
      {
        title: 'Send this email?',
        message: <>From <b>{account.email}</b> to <b>{to}</b>: “{v.subject}”. Check for any [bracketed] placeholders first.</>,
        yes: 'Send',
      },
      async () => {
        await api.sendDraft((await save()).id)
        toast.success(`Sent to ${v.to_email}`)
        onChanged(true)
      },
      'send',
    )
  }

  const remove = (d: Draft) =>
    runIf({ title: 'Delete this draft?' }, async () => {
      await api.deleteDraft(d.id)
      onChanged(false)
      onClose()
    }, 'delete')

  const placeholders = /\[[^\]]{2,40}\]/.test(v.body)
  const incomplete = busy || !v.subject || !v.body || !v.to_email
  return (
    <Modal title={replyTo ? 'Reply' : draft ? 'Edit draft' : 'New email'} onClose={onClose}>
      <form className="form-grid" onSubmit={submit(saveDraft, 'save')}>
        <Choice label="Type" of={KINDS} {...field('kind')} disabled={!!replyTo} />
        <Choice label="About application" of={apps.map((a) => [a.id, `${a.company} — ${a.role}`])} none="— None —" {...field('application_id', idOrNull)} />
        <Box label="To (email)" type="email" {...field('to_email')} value={v.to_email} placeholder={replyTo ? 'Filled from the email' : 'name@company.com'} />
        <Box label="To (name)" {...field('to_name')} value={v.to_name} />
        <Choice label="From" wide {...field('account_id', idOrNull)} value={account?.id ?? ''}
          of={accounts.map((a) => [a.id, a.status === 'ok' ? a.email : `${a.email} (needs reconnecting)`])}
          none={accounts.length ? undefined : 'No Gmail connected'} />
        <div className="span2 info-box" style={{ display: 'flex', gap: 10, alignItems: 'flex-end', flexWrap: 'wrap' }}>
          <label className="grow" style={{ color: 'inherit' }}>
            Anything the AI should mention? (optional)
            <input value={instructions} onChange={(e) => setInstructions(e.target.value)} placeholder="e.g. mention my RL project; keep it to 3 lines" />
          </label>
          <button type="button" className="primary" onClick={generate} disabled={busy || (!v.to_email && !replyTo && !seed.contact_id)}>
            {isBusy('ai') ? <Spinner /> : <Icon name="sparkle" />} {draft ? 'Rewrite with AI' : 'Write with AI'}
          </button>
        </div>
        <Box label="Subject" wide {...field('subject')} required />
        <Box label="Message" wide rows={10} {...field('body')} required />
        {placeholders && <div className="warn-box span2">Fill in the [bracketed] placeholders before sending.</div>}
        <div className="actions span2">
          {draft && (
            <button type="button" className="ghost danger" style={{ marginRight: 'auto' }} onClick={() => remove(draft)}>
              Delete draft
            </button>
          )}
          <button type="button" className="ghost" onClick={onClose}>
            Close
          </button>
          <button disabled={incomplete}>{isBusy('save') ? 'Saving…' : 'Save draft'}</button>
          <button type="button" className="primary" onClick={sendNow} disabled={incomplete || placeholders}>
            {isBusy('send') ? <Spinner /> : <Icon name="send" />} Send
          </button>
        </div>
      </form>
    </Modal>
  )
}
