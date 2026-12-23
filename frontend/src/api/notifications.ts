import { del, get, post, put } from './client'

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
  calendar: () => get<CalendarInfo>('/api/calendar'),
  calendarOn: (tz: string) => post<CalendarInfo>('/api/calendar', { tz }),
  calendarOff: () => del<CalendarInfo>('/api/calendar'),

  // notifications on your devices
  notifications: () => get<NotificationsInfo>('/api/notifications'),
  pushSubscribe: (sub: PushSubscriptionJSON, label: string) =>
    post<NotificationsInfo>('/api/notifications/subscribe', { endpoint: sub.endpoint, keys: sub.keys, label }),
  pushUnsubscribe: (endpoint: string) => post<NotificationsInfo>('/api/notifications/unsubscribe', { endpoint }),
  pushRemoveDevice: (id: number) => del<NotificationsInfo>(`/api/notifications/devices/${id}`),
  pushTest: (endpoint = '') => post<{ sent: number; failed: number; errors: string[] }>('/api/notifications/test', { endpoint }),
  notifySettings: (s: NotifySettings) => put<NotificationsInfo>('/api/notifications/settings', s),
  alerts: () => get<AlertInfo[]>('/api/notifications/alerts'),
  dismissAlert: (id: number) => post<NotificationsInfo>(`/api/notifications/alerts/${id}/dismiss`),
  backups: () => get<BackupStatus>('/api/settings/backups'),
}
