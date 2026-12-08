import type { Playback } from '../playback'
import { fmtClock } from '../playback'
import {
  EVENT_LABEL,
  INCIDENT_STATUS_LABEL,
  KIND_COLOR,
  KIND_LABEL,
  PRIORITY_LABEL,
  STATE_LABEL,
  typeLabel,
} from '../labels'
import type { VehicleKind, VehicleStateCode } from '../types'

interface Props {
  pb: Playback
  time: number
  selected: number | null
  onSelect: (id: number | null) => void
}

const fmtMin = (x: number | null | undefined) => (x == null ? '–' : x.toFixed(1))

export function LivePanel({ pb, time, selected, onSelect }: Props) {
  const c = pb.counters(time)
  const incs = pb.incidents(time)
  const vs = pb.vehicles(time)
  const kinds = [...new Set(pb.trace.vehicles.map((v) => v.kind))] as VehicleKind[]
  const states: VehicleStateCode[] = ['IDLE', 'DISPATCHED', 'ON_SCENE', 'RETURNING']
  const waiting = incs.filter((i) => i.status === 'waiting').length
  const m = pb.trace.metrics
  const sel = selected != null ? pb.trace.incidents.find((i) => i.id === selected) : null

  return (
    <div className="panel-body">
      <section className="tiles">
        <div className="tile">
          <span className="tile-label">Çağrı</span>
          <span className="tile-value">{c.calls}</span>
        </div>
        <div className="tile">
          <span className="tile-label">Açık olay</span>
          <span className="tile-value">{incs.length}</span>
          {waiting > 0 && <span className="tile-note">{waiting} araç bekliyor</span>}
        </div>
        <div className="tile">
          <span className="tile-label">Hedefte (≤{pb.trace.meta.target_response_min} dk)</span>
          <span className="tile-value">{c.responded ? `%${Math.round((100 * c.withinTarget) / c.responded)}` : '–'}</span>
        </div>
      </section>

      <section>
        <h3>Filo durumu</h3>
        <table className="fleet">
          <thead>
            <tr>
              <th scope="col">Tip</th>
              {states.map((s) => (
                <th scope="col" key={s}>
                  {STATE_LABEL[s]}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {kinds.map((k) => (
              <tr key={k}>
                <th scope="row">
                  <span className="dot" style={{ background: KIND_COLOR[k] }} />
                  {KIND_LABEL[k]}
                </th>
                {states.map((s) => (
                  <td key={s}>{vs.filter((v) => v.kind === k && v.state === s).length}</td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </section>

      {sel && (
        <section className="detail">
          <div className="detail-head">
            <h3>
              Olay #{sel.id} · {typeLabel(sel.type)}
            </h3>
            <button className="link" onClick={() => onSelect(null)}>
              Kapat
            </button>
          </div>
          <dl>
            <dt>Öncelik</dt>
            <dd>{PRIORITY_LABEL[sel.priority]}</dd>
            <dt>Çağrı</dt>
            <dd>{fmtClock(sel.created)}</dd>
            <dt>Gereken ekip</dt>
            <dd>
              {Object.entries(sel.requirements)
                .map(([k, n]) => `${n} ${KIND_LABEL[k as VehicleKind]}`)
                .join(', ')}
            </dd>
            {Object.entries(sel.arrivals).map(([vid, t]) => {
              const v = pb.trace.vehicles.find((x) => x.id === Number(vid))!
              return [
                <dt key={`t${vid}`}>
                  {KIND_LABEL[v.kind]} #{vid}
                </dt>,
                <dd key={`d${vid}`}>{((t - sel.created) / 60).toFixed(1)} dk'da vardı</dd>,
              ]
            })}
            <dt>Kapanış</dt>
            <dd>{sel.resolved != null ? fmtClock(sel.resolved) : 'Açık'}</dd>
          </dl>
        </section>
      )}

      <section>
        <h3>Açık olaylar</h3>
        {incs.length === 0 ? (
          <p className="muted">Şu an açık olay yok.</p>
        ) : (
          <ul className="incidents">
            {incs
              .sort((a, b) => b.rec.priority - a.rec.priority || a.rec.created - b.rec.created)
              .slice(0, 12)
              .map((i) => (
                <li key={i.rec.id}>
                  <button className={`inc ${i.status}`} onClick={() => onSelect(i.rec.id)}>
                    <span className={`badge ${i.status}`}>{INCIDENT_STATUS_LABEL[i.status]}</span>
                    <span className="inc-title">
                      #{i.rec.id} {typeLabel(i.rec.type)}
                    </span>
                    <span className="muted">
                      {PRIORITY_LABEL[i.rec.priority]} · {i.arrived}/{i.required} araç ·{' '}
                      {Math.floor((time - i.rec.created) / 60)} dk
                    </span>
                  </button>
                </li>
              ))}
          </ul>
        )}
      </section>

      <section>
        <h3>Olay günlüğü</h3>
        <ol className="log">
          {pb.recentEvents(time, 30).map(([t, k, vid, iid], n) => {
            const v = vid != null ? pb.trace.vehicles.find((x) => x.id === vid) : null
            return (
              <li key={`${t}-${n}`}>
                <time>{fmtClock(t)}</time>
                <span>
                  {EVENT_LABEL[k]}
                  {v ? ` · ${KIND_LABEL[v.kind]} #${v.id}` : ''}
                  {iid != null ? ` · olay #${iid}` : ''}
                </span>
              </li>
            )
          })}
        </ol>
      </section>

      <section>
        <h3>Koşu sonu özet</h3>
        <dl className="summary">
          <dt>İlk varış ort. / p90</dt>
          <dd>
            {fmtMin(m.first_resp_mean_min)} / {fmtMin(m.first_resp_p90_min)} dk
          </dd>
          <dt>Tam ekip ort.</dt>
          <dd>{fmtMin(m.full_resp_mean_min)} dk</dd>
          <dt>Kritik olaylarda hedefte</dt>
          <dd>{m.critical_within_target_pct == null ? '–' : `%${m.critical_within_target_pct.toFixed(0)}`}</dd>
          <dt>Dönüşten atama</dt>
          <dd>{m.reroutes}</dd>
          <dt>Karar süresi</dt>
          <dd>{m.decision_ms_mean == null ? '–' : `${m.decision_ms_mean.toFixed(2)} ms`}</dd>
        </dl>
      </section>
    </div>
  )
}
