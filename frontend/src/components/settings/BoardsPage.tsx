import { api } from '../../api'
import type { Preferences, SourcesData } from '../../api'
import { useLoad } from '../../hooks'
import { plural } from '../../util'
import { AlertLinks } from '../discover/AlertEmails'
import { ListBox, Switch } from '../form'
import { Skeleton } from '../ui'
import { SaveBar } from './SaveBar'
import { Section } from './Section'
import { NEXT_CHECK, useSaved } from './useSaved'

type Board = SourcesData['boards'][number]

/** Where jobs come from besides companies' own sites: search services, feeds, and the alert emails of sites that can't be read. */
export function BoardsPage({ saved, onSaved }: { saved: Preferences; onSaved: (p: Preferences) => void }) {
  const { data } = useLoad(api.jobSources)
  const { values: p, set, tick, round, bar, onSubmit } = useSaved(saved, api.savePreferences, onSaved, NEXT_CHECK)
  const boards = data?.boards ?? []
  const idle = (b: Board) => b.remote_only && !p.remote_ok
  const remote = boards.filter(idle)
  const keyless = boards.filter((b) => !b.configured && !idle(b))
  const row = (b: Board) => <Switch key={b.id} {...tick(`use_${b.id}`)} hint={b.about}>{b.name}</Switch>
  return (
    <form className="settings-grid" onSubmit={onSubmit}>
      <Section title="Job boards">
        {!data && <Skeleton rows={3} />}
        {boards.filter((b) => b.configured && !idle(b)).map(row)}
        {remote.length > 0 && (
          <details className="more">
            <summary>{plural(remote.length, 'board')} for remote jobs, not used because you leave remote jobs out</summary>
            {remote.map(row)}
          </details>
        )}
        {keyless.length > 0 && (
          <details className="more">
            <summary>{plural(keyless.length, 'more board')} you can set up with a key</summary>
            {keyless.map((b) => (
              <p key={b.id}>
                <b>{b.name}.</b> {b.about} <span className="muted">{b.key_from}</span>
              </p>
            ))}
          </details>
        )}
      </Section>
      <Section title="Job-alert emails"
        hint="LinkedIn, Naukri, Indeed and others can't be read directly, but the alerts they email you can. Turn alerts on there for your roles and cities; with Gmail connected, their jobs show up in Discover.">
        <AlertLinks alerts={data?.alerts ?? []} />
      </Section>
      <Section title="Job feeds" hint="RSS or Atom addresses, one per line.">
        <ListBox key={round} label="Feeds" rows={3} className="mono" value={p.rss_feeds} onChange={(rss_feeds) => set({ rss_feeds })}
          placeholder="https://example.com/jobs.rss" />
      </Section>
      <SaveBar {...bar} />
    </form>
  )
}
