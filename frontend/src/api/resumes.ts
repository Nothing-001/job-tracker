import { saveAs } from '../util'
import { del, get, post, put, send } from './client'

export interface ReviewIssue {
  severity: 'high' | 'medium' | 'low'
  section: string
  problem: string
  fix: string
}
export interface ResumeReview {
  overall_score: number
  summary: string
  strengths: string[]
  issues: ReviewIssue[]
  bullet_rewrites: { original: string; rewritten: string; why: string }[]
  missing_sections: string[]
  ats_notes: string[]
}

export interface ResumeFields {
  name: string
  description: string | null
  link: string | null
  content: string | null
}
export interface Resume extends ResumeFields {
  id: number
  parent_id: number | null
  application_id: number | null
  review: ResumeReview | null
  /** a PDF you attached; without one, the server makes it from the text when you ask for it */
  pdf_path: string | null
  /** what whoever you send the PDF to sees */
  pdf_name: string
  created_at: string
}

export const resumesApi = {
  listResumes: () => get<Resume[]>('/api/resumes'),
  createResume: (body: ResumeFields) => post<Resume>('/api/resumes', body),
  updateResume: (id: number, body: ResumeFields) => put<Resume>(`/api/resumes/${id}`, body),
  deleteResume: (id: number) => del<void>(`/api/resumes/${id}`),

  uploadPdf: (id: number, file: File) => {
    const form = new FormData()
    form.append('file', file)
    return post<Resume>(`/api/resumes/${id}/pdf`, form)
  },
  compilePdf: (id: number) => post<Resume>(`/api/resumes/${id}/compile`),
  latexStatus: () => get<{ available: boolean; compiler: string | null }>('/api/resumes/latex/status'),
  removePdf: (id: number) => del<Resume>(`/api/resumes/${id}/pdf`),
  downloadPdf: async (r: Resume) => saveAs(await (await send(`/api/resumes/${r.id}/pdf`)).blob(), r.pdf_name),
}
