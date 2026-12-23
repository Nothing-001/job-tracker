import { plural } from '../../util'
import Icon from '../Icon'
import { Spinner } from '../ui'
import type { FillState } from './useFormFilling'

/** What the form-filling browser has done so far, and what it left for you. */
export function FillCard({ fill, onClose, onSubmitted }: { fill: FillState; onClose: () => void; onSubmitted?: () => void }) {
  return (
    <div className="card autofill-card" role="status">
      <div className="section-head">
        <h2>
          <Icon name="bolt" size={16} /> Application form
        </h2>
        <button className="icon-btn" onClick={onClose} aria-label="Close">
          <Icon name="x" size={14} />
        </button>
      </div>
      <p style={{ marginTop: 0 }}>{fill.message}</p>
      {fill.warnings.map((w) => (
        <div key={w} className="warn-box">
          {w}
        </div>
      ))}
      {fill.waiting && <Spinner label="Waiting for the browser to finish filling…" />}
      {fill.result && (
        <div className="facts">
          {fill.result.error ? (
            <div className="error">{fill.result.error}</div>
          ) : (
            <div className="info-box">
              Filled {plural(fill.result.filled ?? 0, 'field')} so far. While the browser window is open
              it fills each new step as it appears. Review everything, then click Next and Submit yourself.
            </div>
          )}
          {!!fill.result.needs_input?.length && (
            <div>
              <b>Needs you</b> (outlined in orange):
              <ul className="plain">
                {fill.result.needs_input.map((n) => (
                  <li key={n}>{n}</li>
                ))}
              </ul>
            </div>
          )}
          {!!fill.result.left_alone?.length && (
            <div className="muted small-text">
              <Icon name="shield" size={13} /> Left for you on purpose: {fill.result.left_alone.join(', ')}
            </div>
          )}
          {onSubmitted && (
            <div className="actions" style={{ justifyContent: 'flex-start' }}>
              <button className="primary small" onClick={onSubmitted}>
                I submitted it: mark as Applied
              </button>
            </div>
          )}
        </div>
      )}
    </div>
  )
}
