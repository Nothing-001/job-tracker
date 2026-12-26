import { useEffect } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { api } from '../api'
import type { SettingsData } from '../api'
import { useToast } from '../components/Feedback'
import { Account } from '../components/settings/Account'
import { AnswersForm } from '../components/settings/AnswersForm'
import { Backups } from '../components/settings/Backups'
import { BoardsPage } from '../components/settings/BoardsPage'
import { CalendarFeed } from '../components/settings/CalendarFeed'
import { CompaniesPage } from '../components/settings/CompaniesPage'
import { FactsForm } from '../components/settings/FactsForm'
import { GmailCard } from '../components/settings/GmailCard'
import { PhoneApp } from '../components/settings/PhoneApp'
import { Problems } from '../components/settings/Problems'
import { ProfileForm } from '../components/settings/ProfileForm'
import { Services } from '../components/settings/Services'
import { WhatToLookFor } from '../components/settings/WhatToLookFor'
import { Back, PageHeader, Skeleton } from '../components/ui'
import { useLoad, useMedia } from '../hooks'
import { fades, useWay } from '../motion'

const MENU = [
  { title: 'Finding jobs', pages: [
    { k: 'search', label: 'What to look for', about: 'Roles, places and level, and what to leave out' },
    { k: 'companies', label: 'Companies', about: 'Whose careers sites are checked' },
    { k: 'boards', label: 'Job boards and alerts', about: 'Search services, alert emails and feeds' },
  ] },
  { title: 'Applying', pages: [
    { k: 'profile', label: 'Your details', about: 'What application forms ask for' },
    { k: 'facts', label: 'Facts for the AI', about: "What's true about you beyond your resume" },
    { k: 'answers', label: 'Saved answers', about: 'For questions that keep coming up on forms' },
  ] },
  { title: 'This app', pages: [
    { k: 'gmail', label: 'Gmail', about: 'The inboxes it reads and sends from' },
    { k: 'phone', label: 'Phone and calendar', about: 'Installing it, notifications, your calendar' },
    { k: 'status', label: 'Backups and status', about: 'Whether everything works' },
    { k: 'account', label: 'Look and account', about: 'Light or dark, password, signing out' },
  ] },
] as const
const PAGES = MENU.flatMap((group) => [...group.pages])
type PageKey = (typeof PAGES)[number]['k']
const BEFORE: Record<string, PageKey> = { connections: 'status' } // addresses in notifications sent before 24 Dec 2026

/** Settings: a menu, and one short page at a time beside it. On a phone the menu comes first, and each page leads back to it. */
export default function Settings() {
  const toast = useToast()
  const [params, setParams] = useSearchParams()
  const asked = params.get('tab') ?? ''
  const page = PAGES.find((p) => p.k === (BEFORE[asked] ?? asked))
  const shown = page ?? PAGES[0]
  const oneByOne = useMedia('(max-width: 960px)') // no room for the menu and a page: a page then lies behind the menu
  const way = useWay(page?.k ?? '', oneByOne && page ? 1 : 0)
  const { data, setData } = useLoad(api.settings)
  // What a page saves comes back here, because its form starts from it the next time.
  const saved = (part: Partial<SettingsData>) => setData((d) => d && { ...d, ...part })

  // Coming back from Google's consent screen.
  useEffect(() => {
    const g = params.get('gmail')
    if (!g) return
    if (g === 'connected') toast.success(`Connected ${params.get('msg') ?? 'Gmail'}. The first sync runs within a minute.`)
    else toast.error(params.get('msg') ?? 'Gmail connection failed')
    setParams({ tab: 'gmail' }, { replace: true })
  }, [params, setParams, toast])

  return (
    <div className={`wide settings ${page ? 'picked' : ''}`}>
      <PageHeader title="Settings" />
      <Problems />
      <div className="settings-columns" data-way={way}>
        {!(oneByOne && page) && (
          <nav className="settings-menu" aria-label="Settings" ref={fades}>
            {MENU.map((group) => (
              <div key={group.title}>
                <h3>{group.title}</h3>
                {group.pages.map((p) => (
                  <Link key={p.k} to={`?tab=${p.k}`} aria-current={p === shown ? 'page' : undefined}>
                    {p.label}
                    <span className="muted small-text">{p.about}</span>
                  </Link>
                ))}
              </div>
            ))}
          </nav>
        )}
        {(page || !oneByOne) && (
          <div key={shown.k} className="settings-page" ref={fades}>
            {oneByOne && <Back to="/settings">Settings</Back>}
            <h2>{shown.label}</h2>
            <p className="muted">{shown.about}</p>
            {data ? <OnePage k={shown.k} data={data} saved={saved} /> : <Skeleton rows={4} />}
          </div>
        )}
      </div>
    </div>
  )
}

function OnePage({ k, data, saved }: { k: PageKey; data: SettingsData; saved: (part: Partial<SettingsData>) => void }) {
  const search = { saved: data.preferences, onSaved: (preferences: SettingsData['preferences']) => saved({ preferences }) }
  const profile = { saved: data.profile, onSaved: (p: SettingsData['profile']) => saved({ profile: p }) }
  switch (k) {
    case 'search': return <WhatToLookFor {...search} />
    case 'companies': return <CompaniesPage {...search} />
    case 'boards': return <BoardsPage {...search} />
    case 'profile': return <ProfileForm {...profile} />
    case 'facts': return <FactsForm {...profile} />
    case 'answers': return <AnswersForm saved={data.answers} onSaved={(answers) => saved({ answers })} />
    case 'gmail': return <GmailCard />
    case 'phone': return <div className="settings-grid"><PhoneApp /><CalendarFeed /></div>
    case 'status': return <div className="settings-grid"><Backups /><Services data={data} /></div>
    case 'account': return <Account />
  }
}
