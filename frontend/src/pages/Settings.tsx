import { useEffect } from 'react'
import { useSearchParams } from 'react-router-dom'
import { api } from '../api'
import type { SettingsData } from '../api'
import { useToast } from '../components/Feedback'
import { Account } from '../components/settings/Account'
import { AnswersForm } from '../components/settings/AnswersForm'
import { Backups } from '../components/settings/Backups'
import { CalendarFeed } from '../components/settings/CalendarFeed'
import { GmailCard } from '../components/settings/GmailCard'
import { JobSearchForm } from '../components/settings/JobSearchForm'
import { PhoneApp } from '../components/settings/PhoneApp'
import { Problems } from '../components/settings/Problems'
import { ProfileForm } from '../components/settings/ProfileForm'
import { Services } from '../components/settings/Services'
import { PageHeader, Skeleton, Tabs } from '../components/ui'
import { useLoad } from '../hooks'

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
        <JobSearchForm initial={data.preferences} onSaved={(preferences) => saved({ preferences })} />
      ) : tab === 'connections' ? (
        <div className="settings-grid">
          <Problems />
          <GmailCard />
          <PhoneApp />
          <CalendarFeed />
          <Backups />
          <Services data={data} />
        </div>
      ) : (
        <Account />
      )}
    </div>
  )
}
