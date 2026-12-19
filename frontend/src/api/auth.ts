import { json, request } from './client'

export interface User {
  id: number
  email: string
  name: string
}

export const authApi = {
  authOptions: () => request<{ registration_open: boolean }>('/api/auth/options'),
  register: (email: string, name: string, password: string) =>
    request<{ access_token: string }>('/api/auth/register', {
      method: 'POST',
      body: json({ email, name, password }),
    }),
  login: (email: string, password: string) =>
    request<{ access_token: string }>('/api/auth/login', {
      method: 'POST',
      body: new URLSearchParams({ username: email, password }),
    }),
  me: () => request<User>('/api/auth/me'),

  changePassword: (current_password: string, new_password: string) =>
    request<{ access_token: string }>('/api/auth/change-password', { method: 'POST', body: json({ current_password, new_password }) }),
  logoutAll: () => request<void>('/api/auth/logout-all', { method: 'POST' }),
  deleteAccount: (password: string) => request<void>('/api/auth/delete-account', { method: 'POST', body: json({ password }) }),
}
