import { useEffect, useEffectEvent } from 'react'
import type { ReactNode } from 'react'
import { createPortal } from 'react-dom'
import { fades } from '../motion'

const open: (() => void)[] = [] // what closes each dialog on the screen, the one in front last
window.addEventListener('keydown', (e) => e.key === 'Escape' && open.at(-1)?.())

/** What a dialog stands on, over the whole page. Pressing beside the dialog closes it, and so does Escape: the one in front first. */
export function Shade({ onClose, children }: { onClose: () => void; children: ReactNode }) {
  const close = useEffectEvent(onClose)
  useEffect(() => {
    const mine = () => close()
    open.push(mine)
    return () => void open.splice(open.indexOf(mine), 1)
  }, [])
  return createPortal(
    <div className="modal-backdrop" ref={fades} onMouseDown={(e) => e.target === e.currentTarget && onClose()}>
      {children}
    </div>,
    document.body,
  )
}

export default function Modal({ title, onClose, children }: { title: string; onClose: () => void; children: ReactNode }) {
  return (
    <Shade onClose={onClose}>
      <div className="modal card" role="dialog" aria-label={title}>
        <div className="modal-head">
          <h2>{title}</h2>
          <button className="ghost small" onClick={onClose} aria-label="Close">
            ✕
          </button>
        </div>
        {children}
      </div>
    </Shade>
  )
}
