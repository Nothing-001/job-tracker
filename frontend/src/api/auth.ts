import { get, post } from './client'

export interface User {
  id: number
  email: string
  name: string
}

interface Token {
  access_token: string
}

export const authApi = {
  authOptions: () => get<{ registration_open: boolean; first: boolean }>('/api/auth/options'),
  register: (email: string, name: string, password: string) => post<Token>('/api/auth/register', { email, name, password }),
  login: (email: string, password: string) => post<Token>('/api/auth/login', new URLSearchParams({ username: email, password })),
  me: () => get<User>('/api/auth/me'),
  changePassword: (current_password: string, new_password: string) =>
    post<Token>('/api/auth/change-password', { current_password, new_password }),
  logoutAll: () => post<void>('/api/auth/logout-all'),
  deleteAccount: (password: string) => post<void>('/api/auth/delete-account', { password }),
}
