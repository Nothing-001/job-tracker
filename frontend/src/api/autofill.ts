import { get, post } from './client'

/** A question that the form still asks, and that the AI may answer. */
export interface OpenQuestion {
  id: number
  question: string
  options: string[]
  long: boolean // a box for more than a line
  most: number // characters that it takes; 0 when it doesn't say
  coming: boolean // the AI is writing the answer, and it goes in by itself
}
export interface AnswerDraft {
  id: number
  answer: string
  quote: string // the words on your resume or in your facts that back it; '' when it's that they don't name the company
  unbacked: string[] // names and numbers in it that neither of them has
  backup: boolean // one of the free backups wrote it, not Claude
  doubt: string // what a second look at it found; '' when nothing
}
export interface AutofillResult {
  /** What the browser window is doing: finding the way to the form, waiting for you (note says for what), or filling each step as you
   * reach it. 'none' until it has opened, 'ended' once it's closed. */
  state: 'none' | 'looking' | 'waiting' | 'filled' | 'ended'
  note: string
  /** It has come to a form that anybody could have made, and asks whether it's the company's: autofillGoOn says yes. */
  asks: boolean
  filled: number
  needs_input: string[]
  left_alone: string[]
  /** Of what needs you, the questions that the AI may answer. */
  open: OpenQuestion[]
  /** The AI is at them. */
  busy: boolean
  /** The ones it has been asked, by their numbers. */
  tried: number[]
  /** What it answered that waits for you: a yes or no, a number, a choice, or something to check first. */
  drafts: AnswerDraft[]
  /** Why it couldn't answer; '' when nothing went wrong. */
  trouble: string
  /** The long answers that it has put into the form: read them there. */
  written: { question: string; answer: string; quote: string }[]
  /** What they say about AI in an application, on the form or in the job's description: then nothing goes in that the AI wrote. */
  ai_rule: string
  /** The fields with something in them that the AI wrote. */
  by_ai: string[]
  /** What came of the answers you approved, by the question's number: "in", or why it didn't go in. */
  put_in: Record<string, string>
  /** The company's own posting, when the job's link led to a page that only lists it. */
  posting_url: string | null
  /** Where you can go on in your own browser: a site the window doesn't open (LinkedIn), or that doesn't let it in. */
  open_url: string | null
  error: string | null
}
export interface AutofillStatus {
  enabled: boolean
  playwright_installed: boolean
  is_owner: boolean
  browser: string
}

export const autofillApi = {
  autofillStatus: () => get<AutofillStatus>('/api/autofill/status'),
  autofill: (appId: number, resume_id: number | null) =>
    post<{ started: boolean; message: string; warnings: string[] }>(`/api/applications/${appId}/autofill`, { resume_id }),
  autofillResult: (appId: number) => get<AutofillResult>(`/api/applications/${appId}/autofill`),
  autofillGoOn: (appId: number) => post<AutofillResult>(`/api/applications/${appId}/autofill/go-on`),
  answerTheRest: (appId: number) => post<AutofillResult>(`/api/applications/${appId}/autofill/drafts`),
  approveAnswer: (appId: number, id: number, answer: string) => post<AutofillResult>(`/api/applications/${appId}/autofill/answers`, { id, answer }),
}
