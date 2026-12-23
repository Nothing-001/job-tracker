// Discover → Rate: your ratings, and how each way of ranking jobs does on them.

import { get, post, put } from './client'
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
  meaning: { state: 'ready' | 'missing' | 'downloading' | 'error'; detail: string; busy: boolean }
  providers: { at: string; postings: number; providers: ProviderResult[]; note?: string } | null
  compare: { state: 'running' | 'done' | 'error'; error: string | null } | null
}

export const rankingApi = {
  ranking: () => get<RankingInfo>('/api/ranking'),
  nextToRate: (skip: number[]) => get<Posting | null>(`/api/ranking/next?skip=${skip.join(',')}`),
  ratePosting: (id: number, label: number | null) => post<Posting>(`/api/jobs/${id}/label`, { label }),
  chooseRanker: (ranker: Ranker) => put<RankingInfo>('/api/ranking/ranker', { ranker }),
  prepareMeaning: () => post<RankingInfo>('/api/ranking/meaning'),
  compareProviders: () => post<RankingInfo>('/api/ranking/compare'),
}
