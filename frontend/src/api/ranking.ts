// Discover → Rate: your ratings, and how each way of ranking jobs does on them.

import { json, request } from './client'
import type { Posting } from './jobs'

export type Ranker = 'keywords' | 'meaning' | 'learned'

export interface RankingMetric {
  name: string
  label: string
  n: number
  precision_at_10: number
  ndcg_at_10: number
  auc: number | null
}

export interface ProviderResult {
  name: string
  label: string
  scored?: number
  seconds?: number
  precision?: number | null
  auc?: number | null
  mean_gap?: number | null
  rank_agreement?: number | null
  error?: string
}

export interface RankingInfo {
  ranker: Ranker
  labels: { good: number; maybe: number; no: number }
  evaluation: { metrics: RankingMetric[]; random_precision: number | null; note?: string }
  learned_ready: boolean
  learned_note: string
  model_trained_at: string | null
  meaning: { state: 'ready' | 'missing' | 'downloading' | 'error' | 'no-packages'; detail: string; busy: boolean }
  providers: { at: string; postings: number; providers: ProviderResult[]; note?: string } | null
  compare: { state: 'running' | 'done' | 'error'; detail: string } | null
}

export const rankingApi = {
  ranking: () => request<RankingInfo>('/api/ranking'),
  nextToRate: (skip: number[]) => request<Posting | null>(`/api/ranking/next?skip=${skip.join(',')}`),
  ratePosting: (id: number, label: number | null) =>
    request<Posting>(`/api/jobs/${id}/label`, { method: 'POST', body: json({ label }) }),
  chooseRanker: (ranker: Ranker) => request<RankingInfo>('/api/ranking/ranker', { method: 'PUT', body: json({ ranker }) }),
  prepareMeaning: () => request<RankingInfo>('/api/ranking/meaning', { method: 'POST' }),
  compareProviders: () => request<RankingInfo>('/api/ranking/compare', { method: 'POST' }),
}
