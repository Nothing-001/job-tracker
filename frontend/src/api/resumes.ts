import { json, request, send } from './client'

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

export interface Resume {
  id: number
  name: string
  description: string | null
  link: string | null
  content: string | null
  parent_id: number | null
  application_id: number | null
  review: ResumeReview | null
  pdf_path: string | null
  created_at: string
}

export const resumesApi = {
  listResumes: () => request<Resume[]>('/api/resumes'),
  createResume: (body: Partial<Resume>) => request<Resume>('/api/resumes', { method: 'POST', body: json(body) }),
  updateResume: (id: number, body: Partial<Resume>) =>
    request<Resume>(`/api/resumes/${id}`, { method: 'PUT', body: json(body) }),
  deleteResume: (id: number) => request<void>(`/api/resumes/${id}`, { method: 'DELETE' }),

  uploadPdf: (resumeId: number, file: File) => {
    const fd = new FormData()
    fd.append('file', file)
    return request<Resume>(`/api/resumes/${resumeId}/pdf`, { method: 'POST', body: fd })
  },
  compilePdf: (resumeId: number) => request<Resume>(`/api/resumes/${resumeId}/compile`, { method: 'POST' }),
  latexStatus: () => request<{ available: boolean; compiler: string | null }>('/api/resumes/latex/status'),
  downloadPdf: async (resumeId: number, filename: string) => {
    const res = await send(`/api/resumes/${resumeId}/pdf`)
    const url = URL.createObjectURL(await res.blob())
    const a = document.createElement('a')
    a.href = url
    a.download = filename
    a.click()
    setTimeout(() => URL.revokeObjectURL(url), 1000)
  },
}
