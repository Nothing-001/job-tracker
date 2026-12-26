import { createContext, useCallback, useContext, useMemo, useRef, useState } from 'react'
import type { ReactNode } from 'react'
import { glides } from '../motion'
import Icon from './Icon'
import { Shade } from './Modal'

// ------------------------------------------------------------------ toasts
type Kind = 'success' | 'error' | 'info'
interface Toast {
  id: number
  kind: Kind
  text: string
}
interface ToastApi {
  success: (t: string) => void
  error: (t: string) => void
  info: (t: string) => void
}

const ToastCtx = createContext<ToastApi | null>(null)

// ------------------------------------------------------------------ confirm dialog
export interface Question {
  title: string
  message?: ReactNode
  /** What the button that says yes says. Without it, it's a red Delete. */
  yes?: string
  danger?: boolean
}
type ConfirmFn = (q: Question) => Promise<boolean>
const ConfirmCtx = createContext<ConfirmFn | null>(null)

export function FeedbackProvider({ children }: { children: ReactNode }) {
  const [toasts, setToasts] = useState<Toast[]>([])
  const next = useRef(1)
  const push = useCallback((kind: Kind, text: string) => {
    const id = next.current++
    setToasts((t) => [...t.slice(-3), { id, kind, text }])
    setTimeout(() => setToasts((t) => t.filter((x) => x.id !== id)), kind === 'error' ? 7000 : 4500)
  }, [])
  const toastApi = useMemo<ToastApi>(
    () => ({ success: (t) => push('success', t), error: (t) => push('error', t), info: (t) => push('info', t) }),
    [push],
  )

  const [dialog, setDialog] = useState<(Question & { resolve: (v: boolean) => void }) | null>(null)
  const confirm = useCallback<ConfirmFn>((q) => new Promise((resolve) => setDialog({ ...q, resolve })), [])
  const close = (v: boolean) => {
    dialog?.resolve(v)
    setDialog(null)
  }

  return (
    <ToastCtx.Provider value={toastApi}>
      <ConfirmCtx.Provider value={confirm}>
        {children}
        <div className="toasts" role="status" aria-live="polite" ref={glides}>
          {toasts.map((t) => (
            <div key={t.id} className={`toast ${t.kind}`}>
              <Icon name={t.kind === 'error' ? 'alert' : t.kind === 'success' ? 'check' : 'sparkle'} size={16} />
              <span>{t.text}</span>
              <button className="icon-btn" aria-label="Dismiss" onClick={() => setToasts((x) => x.filter((y) => y.id !== t.id))}>
                <Icon name="x" size={14} />
              </button>
            </div>
          ))}
        </div>
        {dialog && (
          <Shade onClose={() => close(false)}>
            <div className="modal card confirm" role="alertdialog" aria-labelledby="confirm-title">
              <h2 id="confirm-title">{dialog.title}</h2>
              {dialog.message && <div className="muted confirm-msg">{dialog.message}</div>}
              <div className="actions">
                <button className="ghost" onClick={() => close(false)} autoFocus>
                  Cancel
                </button>
                <button className={(dialog.danger ?? !dialog.yes) ? 'danger-solid' : 'primary'} onClick={() => close(true)}>
                  {dialog.yes ?? 'Delete'}
                </button>
              </div>
            </div>
          </Shade>
        )}
      </ConfirmCtx.Provider>
    </ToastCtx.Provider>
  )
}

// eslint-disable-next-line react-refresh/only-export-components
export function useToast(): ToastApi {
  const t = useContext(ToastCtx)
  if (!t) throw new Error('useToast outside FeedbackProvider')
  return t
}

// eslint-disable-next-line react-refresh/only-export-components
export function useConfirm(): ConfirmFn {
  const c = useContext(ConfirmCtx)
  if (!c) throw new Error('useConfirm outside FeedbackProvider')
  return c
}
