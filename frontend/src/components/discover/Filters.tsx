// What narrows a Discover list: a search, where the jobs come from, their order and, on New, the lowest score and pay.
import { useState } from 'react'
import type { PostingPage } from '../../api'
import { Options } from '../form'
import Icon from '../Icon'
import type { Chosen, From, View } from './types'

const SORTS = [['match', 'Best match first'], ['pay', 'Highest pay first'], ['newest', 'Newest first']] as const
const FROM = [['all', 'All sources'], ['company', 'Company careers sites'], ['alerts', 'Job-alert emails'], ['boards', 'Job boards & feeds']] as const
const MOST_PAY = 30 // lakhs a year

interface Props {
  view: View
  chosen: Chosen
  onChange: (some: Partial<Chosen>) => void
  /** the lowest score that counts: the chosen one, or your own once Settings has said it */
  minScore: number | null
  /** the lowest pay, likewise */
  minPay: number | null
  /** how many jobs the tab has from each kind of source, once that's known */
  counts?: PostingPage['counts']
}

export function Filters({ view, chosen, onChange, minScore, minPay, counts }: Props) {
  const { q, from, sort, min, pay } = chosen
  const [open, setOpen] = useState(false) // on a phone, where they wait behind a button
  const on = [from !== 'all', sort !== 'match', view === 'new' && min !== null, view === 'new' && pay !== null].filter(Boolean).length
  return (
    <div className={`toolbar folds ${open ? 'open' : ''}`}>
      <div className="input-icon">
        <Icon name="search" />
        <input placeholder="Search title, company, location" value={q} onChange={(e) => onChange({ q: e.target.value })} />
      </div>
      <button className="filters" onClick={() => setOpen(!open)} aria-expanded={open}>
        Filters{on > 0 && ` (${on})`}
      </button>
      <select value={from} onChange={(e) => onChange({ from: e.target.value as From })} aria-label="Where from">
        <Options of={FROM.map(([k, name]) => [k, counts ? `${name} (${counts[k]})` : name])} />
      </select>
      <select value={sort} onChange={(e) => onChange({ sort: e.target.value as Chosen['sort'] })} aria-label="Sort">
        <Options of={SORTS} />
      </select>
      {view === 'new' && (
        <div className="sliders">
          <Slider name="Min score" value={minScore ?? 0} most={100} step={5} says={String(minScore ?? 0)} onChange={(least) => onChange({ min: least })} />
          <Slider name="Min pay" value={minPay ?? 0} most={MOST_PAY} step={1} says={minPay ? `₹${minPay} LPA` : 'Any'} onChange={(least) => onChange({ pay: least })}
            hint="Goes by the top of a job's pay range, stated or estimated. Jobs whose pay isn't known stay, and so do internships." />
        </div>
      )}
    </div>
  )
}

interface SliderProps {
  name: string
  value: number
  most: number
  step: number
  /** the value in words */
  says: string
  hint?: string
  onChange: (value: number) => void
}

function Slider({ name, value, most, step, says, hint, onChange }: SliderProps) {
  return (
    <label className="check" title={hint}>
      <span>{name}</span>
      <input type="range" min={0} max={most} step={step} value={value} aria-valuetext={says} onChange={(e) => onChange(Number(e.target.value))} />
      <b>{says}</b>
    </label>
  )
}
