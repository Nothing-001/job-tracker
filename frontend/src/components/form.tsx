// The parts forms are made of. A box gets what it shows from useForm (hooks.ts): <Box label="City" {...field('city')} />.
import { useState } from 'react'
import type { ComponentProps, ReactNode } from 'react'
import { label as nameOf } from '../api'

interface Labelled {
  label: ReactNode
  /** Under the box: what to put in it. */
  hint?: ReactNode
  /** As wide as the form, instead of half of it. */
  wide?: boolean
}

function Field({ label, hint, wide, children }: Labelled & { children: ReactNode }) {
  return (
    <label className={wide ? 'span2' : undefined}>
      {label}
      {children}
      {hint && <span className="hint-text">{hint}</span>}
    </label>
  )
}

type Input = Omit<ComponentProps<'input'>, 'onChange'> & { onChange: (e: { target: { value: string } }) => void }

/** A box to type in; with `rows`, one for longer text. */
export function Box({ label, hint, wide, rows, ...box }: Labelled & Input & { rows?: number }) {
  return (
    <Field label={label} hint={hint} wide={wide}>
      {rows ? <textarea rows={rows} {...(box as ComponentProps<'textarea'>)} /> : <input {...box} />}
    </Field>
  )
}

/** Something to choose from: a word, shown by its label, or [value, what it says]. */
export type Choices = readonly (string | readonly [string | number, ReactNode])[]

/** The <option>s of a list. `none` is what the empty choice says, if there is one. */
export function Options({ of, none }: { of: Choices; none?: string }) {
  return (
    <>
      {none !== undefined && <option value="">{none}</option>}
      {of.map((x) => {
        const [value, says] = typeof x === 'string' ? [x, nameOf(x)] : x
        return (
          <option key={value} value={value}>
            {says}
          </option>
        )
      })}
    </>
  )
}

/** A list to choose one thing from. */
export function Choice({ label, hint, wide, of, none, ...select }: Labelled & ComponentProps<'select'> & { of: Choices; none?: string }) {
  return (
    <Field label={label} hint={hint} wide={wide}>
      <select {...select}>
        <Options of={of} none={none} />
      </select>
    </Field>
  )
}

/** Something to tick. */
export function Check({ children, className = '', ...box }: ComponentProps<'input'>) {
  return (
    <label className={`check ${className}`.trim()}>
      <input type="checkbox" {...box} /> {children}
    </label>
  )
}

interface EndProps {
  busy: boolean
  error?: string | null
  /** What the button that sends the form says, and while it's being sent. */
  save?: string
  saving?: string
  disabled?: boolean
  onCancel?: () => void
  /** Another button, at the start of the line. */
  children?: ReactNode
}

/** The end of a form: what went wrong, Cancel, and the button that sends it. */
export function FormEnd({ busy, error, save = 'Save', saving = 'Saving…', disabled, onCancel, children }: EndProps) {
  return (
    <>
      {error && <div className="error span2">{error}</div>}
      <div className="actions span2">
        {children}
        {onCancel && (
          <button type="button" className="ghost" onClick={onCancel}>
            Cancel
          </button>
        )}
        <button className="primary" disabled={busy || disabled}>
          {busy ? saving : save}
        </button>
      </div>
    </>
  )
}

/** Something that's on or off, as a line of its own: what it is, a hint, and a switch at the end. */
export function Switch({ children, hint, ...box }: { hint?: ReactNode } & ComponentProps<'input'>) {
  return (
    <label className="switch-row">
      <span className="grow">
        <span className="switch-name">{children}</span>
        {hint && <span className="hint-text">{hint}</span>}
      </span>
      <input type="checkbox" role="switch" className="switch" {...box} />
    </label>
  )
}

interface ListProps extends Omit<ComponentProps<typeof Box>, 'value' | 'onChange' | 'rows'> {
  value: string[]
  onChange: (list: string[]) => void
  /** One per line, in a box this many lines high. Otherwise separated by commas, on one line. */
  rows?: number
}

/** A box for several things. What you type stays as you typed it: give it another `key` to start again from `value`. */
export function ListBox({ value, onChange, rows, ...box }: ListProps) {
  const [text, setText] = useState(value.join(rows ? '\n' : ', '))
  const type = (now: string) => {
    setText(now)
    onChange(now.split(rows ? '\n' : /[,\n]/).map((x) => x.trim()).filter(Boolean))
  }
  return <Box {...box} rows={rows} value={text} onChange={(e) => type(e.target.value)} />
}
