import { json, request } from './client'

export interface CalendarInfo {
  enabled: boolean
  path: string | null // the feed's address on the server, /api/calendar/<secret>.ics
  public_origin: string | null // the public link while it's on
  private_origin: string | null // the same address while only your Tailscale devices can reach it
  tz: string | null
}

export interface PushDevice {
  id: number
  label: string
  endpoint: string
  created_at: string
  last_sent_at: string | null
  last_error: string | null
}

export interface NotifySettings {
  matches: boolean
  alerts: boolean
  digest: boolean
  alert_setup: boolean
  digest_hour: number
  time_zone: string
  ghost_after_days: number
}

export interface AlertInfo {
  id: number
  kind: string
  title: string
  detail: string
  url: string
  first_at: string
  last_at: string
  notified_at: string | null
}

export interface NotificationsInfo {
  public_key: string
  devices: PushDevice[]
  settings: NotifySettings
  alerts: AlertInfo[]
}

export interface RestoreCheck {
  ok: boolean
  checked_at: string
  copy: string | null
  rows?: Record<string, number>
  pages?: number
  pages_ok?: number
  problems: string[]
  warnings: string[]
}

export interface BackupStatus {
  enabled: boolean
  newest: { name: string; at: string; bytes: number } | null
  count: number
  mirror: string | null
  mirrored: boolean
  problem: string | null
  restore: RestoreCheck | null
}

export const notificationsApi = {
  // your schedule in a calendar app
  calendar: () => request<CalendarInfo>('/api/calendar'),
  calendarOn: (tz: string) => request<CalendarInfo>('/api/calendar', { method: 'POST', body: json({ tz }) }),
  calendarOff: () => request<CalendarInfo>('/api/calendar', { method: 'DELETE' }),

  // notifications on your devices
  notifications: () => request<NotificationsInfo>('/api/notifications'),
  pushSubscribe: (sub: PushSubscriptionJSON, label: string) =>
    request<NotificationsInfo>('/api/notifications/subscribe', {
      method: 'POST',
      body: json({ endpoint: sub.endpoint, keys: sub.keys, label }),
    }),
  pushUnsubscribe: (endpoint: string) =>
    request<NotificationsInfo>('/api/notifications/unsubscribe', { method: 'POST', body: json({ endpoint }) }),
  pushRemoveDevice: (id: number) => request<NotificationsInfo>(`/api/notifications/devices/${id}`, { method: 'DELETE' }),
  pushTest: (endpoint = '') =>
    request<{ sent: number; failed: number; errors: string[] }>('/api/notifications/test', {
      method: 'POST',
      body: json({ endpoint }),
    }),
  notifySettings: (s: NotifySettings) =>
    request<NotificationsInfo>('/api/notifications/settings', { method: 'PUT', body: json(s) }),
  alerts: () => request<AlertInfo[]>('/api/notifications/alerts'),

  dismissAlert: (id: number) => request<NotificationsInfo>(`/api/notifications/alerts/${id}/dismiss`, { method: 'POST' }),
  backups: () => request<BackupStatus>('/api/settings/backups'),
}
