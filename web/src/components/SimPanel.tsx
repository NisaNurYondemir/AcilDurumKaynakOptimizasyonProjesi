import { useState } from 'react'
import type { Playback } from '../playback'
import { fmtClock } from '../playback'
import type { SessionState } from '../engine/types'
import type { SessionReport } from '../engine/client'
import {
  EVENT_LABEL,
  KIND_COLOR,
  KIND_LABEL,
  POLICY_NAME,
  PRIORITY_LABEL,
  ROUTING_OPTIONS,
  STATE_LABEL,
  routingLabel,
  trafficColor,
  typeLabel,
} from '../labels'
import type { PolicyInfo, VehicleKind } from '../types'

interface Props {
  st: SessionState
  pb: Playback
  time: number
  policies: PolicyInfo[]
  types: string[]
  pick: [number, number] | null
  onPick: (p: [number, number] | null) => void
  onAddCall: (lat: number, lon: number, priority: number, type: string) => void
  onTestPoints: () => void
  onPolicy: (p: string) => void
  onRouting: (r: string) => void
  onReport: () => void
  onCloseRoad: (lat: number, lon: number, minutes: number | null) => void
  onReopenRoad: (u: number, v: number) => void
  report: SessionReport | null
  selected: number | null
  onSelect: (id: number | null) => void
  latlon: boolean
}

const fmtMin = (x: number | null | undefined) => (x == null ? '–' : x.toFixed(1))

export function SimPanel(p: Props) {
  const { st, pb, time } = p
  const s = st.stats
  const [type, setType] = useState(p.types[0] ?? '')
  const [prio, setPrio] = useState(4)
  const [lat, setLat] = useState('')
  const [lon, setLon] = useState('')
  const curLat = p.pick ? p.pick[1].toFixed(6) : lat
  const curLon = p.pick ? p.pick[0].toFixed(6) : lon
  const valid = Number.isFinite(parseFloat(curLat)) && Number.isFinite(parseFloat(curLon))
  const byPrio = [4, 3, 2, 1].map((x) => st.queue.filter((q) => q.priority === x).length)
  const sel = p.selected != null ? pb.trace.incidents.find((i) => i.id === p.selected) : null

  return (
    <div className="panel-body">
      <section className="tiles">
        <div className="tile">
          <span className="tile-label">Çağrı (çözülen)</span>
          <span className="tile-value">
            {s.total_calls}
            <small> ({s.resolved_calls})</small>
          </span>
        </div>
        <div className="tile">
          <span className="tile-label">Kuyrukta</span>
          <span className="tile-value">{s.pending_calls}</span>
          {s.pending_calls > 0 && <span className="tile-note">araç bekliyor</span>}
        </div>
        <div className="tile">
          <span className="tile-label">Boş araç</span>
          <span className="tile-value">
            {s.idle_vehicles}
            <small>/{s.vehicles}</small>
          </span>
        </div>
      </section>

      <section className="card">
        <h3>Elle çağrı oluştur</h3>
        {p.latlon ? (
          <>
            <p className="muted small">Haritaya dokunarak konum seçin ya da enlem/boylam girin. Çağrı şu anki simülasyon saatinde oluşur.</p>
            <div className="row">
              <label>
                <span>Enlem</span>
                <input inputMode="decimal" value={curLat} onChange={(e) => { p.onPick(null); setLat(e.target.value) }} placeholder="41.0082" />
              </label>
              <label>
                <span>Boylam</span>
                <input inputMode="decimal" value={curLon} onChange={(e) => { p.onPick(null); setLon(e.target.value) }} placeholder="28.9784" />
              </label>
            </div>
            <div className="row">
              {p.types.length > 1 && (
                <label>
                  <span>Olay tipi</span>
                  <select value={type} onChange={(e) => setType(e.target.value)}>
                    {p.types.map((t) => (
                      <option key={t} value={t}>
                        {typeLabel(t)}
                      </option>
                    ))}
                  </select>
                </label>
              )}
              <label>
                <span>Öncelik</span>
                <select value={prio} onChange={(e) => setPrio(Number(e.target.value))}>
                  {[4, 3, 2, 1].map((x) => (
                    <option key={x} value={x}>
                      {x} · {PRIORITY_LABEL[x]}
                    </option>
                  ))}
                </select>
              </label>
            </div>
            <div className="actions">
              <button className="primary" disabled={!valid} onClick={() => p.onAddCall(parseFloat(curLat), parseFloat(curLon), prio, type)}>
                Çağrı oluştur
              </button>
              <button className="secondary" onClick={p.onTestPoints}>
                5 test noktası ekle
              </button>
            </div>
          </>
        ) : (
          <p className="muted small">Bu sentetik test ağında enlem/boylam yok. Elle çağrı için İstanbul senaryolarından birini seçin.</p>
        )}
      </section>

      {(st.traffic_now || p.latlon) && (
        <section className="card">
          <h3>Trafik ve yol kapatma</h3>
          {st.traffic_now ? (
            <p className="traffic-now">
              <span className="dot" style={{ background: trafficColor(st.traffic_now.arterial) }} />
              Trafik saati {String(st.traffic_now.hour).padStart(2, '0')}:00–{String((st.traffic_now.hour + 1) % 24).padStart(2, '0')}:00. Hız
              çarpanı: ana caddeler {st.traffic_now.arterial.toFixed(2).replace('.', ',')}, ara sokaklar{' '}
              {st.traffic_now.local.toFixed(2).replace('.', ',')} (1 = trafik yok).
            </p>
          ) : (
            <p className="muted small">Bu senaryoda trafik kapalı. Ayarlar'dan açabilirsiniz.</p>
          )}
          {p.latlon && (
            <>
              <p className="muted small">
                Bir yolu kapatmak için haritada yola dokunun ve "Yolu kapat"ı seçin. Rotası o yoldan geçen araçlar bir sonraki kavşakta yeni rotaya
                geçer. Bir noktayı tamamen ulaşılamaz bırakacak kapatma (ör. çıkmaz sokağın tek girişi) yapılmaz.
              </p>
              {p.pick && (
                <div className="row-buttons">
                  <span className="small">Seçili noktadaki yolu kapat:</span>
                  {[15, 30, 60].map((m) => (
                    <button key={m} className="secondary" onClick={() => p.onCloseRoad(p.pick![1], p.pick![0], m)}>
                      {m} dk
                    </button>
                  ))}
                  <button className="secondary" onClick={() => p.onCloseRoad(p.pick![1], p.pick![0], null)}>
                    Süresiz
                  </button>
                </div>
              )}
            </>
          )}
          {(() => {
            const open = (st.trace.closures ?? []).filter(([, , t0, t1]) => t0 <= st.now && (t1 == null || t1 > st.now))
            return open.length > 0 ? (
              <table className="closures">
                <tbody>
                  {open.map(([u, v, t0, t1, name]) => (
                    <tr key={`${u}-${v}-${t0}`}>
                      <td>{name ? name[0].toUpperCase() + name.slice(1) : 'Yol'}</td>
                      <td className="muted">
                        {fmtClock(t0)} → {t1 == null ? 'süresiz' : fmtClock(t1)}
                      </td>
                      <td>
                        <button className="link" onClick={() => p.onReopenRoad(u, v)}>
                          Aç
                        </button>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            ) : null
          })()}
        </section>
      )}

      <section className="card">
        <h3>Algoritmalar</h3>
        <div className="row">
          <label>
            <span>Rota algoritması</span>
            <select value={st.options.routing} onChange={(e) => p.onRouting(e.target.value)}>
              {ROUTING_OPTIONS.map((r) => (
                <option key={r} value={r}>
                  {routingLabel(r)}
                </option>
              ))}
            </select>
          </label>
          <label>
            <span>Atama politikası</span>
            <select value={st.options.policy} onChange={(e) => p.onPolicy(e.target.value)}>
              {p.policies.map((x) => (
                <option key={x.id} value={x.id}>
                  {POLICY_NAME[x.id] ?? x.id}
                </option>
              ))}
            </select>
          </label>
        </div>
        {p.policies.find((x) => x.id === st.options.policy)?.description && (
          <p className="small">
            <b>{POLICY_NAME[st.options.policy] ?? st.options.policy}:</b>{' '}
            {p.policies.find((x) => x.id === st.options.policy)!.description}
          </p>
        )}
        <p className="muted small">
          Değişiklik sonraki rotalar ve atamalar için geçerli olur. Araç seçimi her zaman gerçek varış süresine göre yapılır. Rota algoritması aracın
          izlediği yolu belirler. Greedy daha uzun yol bulabilir ve araç geç varabilir.
        </p>
      </section>

      {sel && (
        <section className="detail">
          <div className="detail-head">
            <h3>
              Olay #{sel.id} · {typeLabel(sel.type)}
            </h3>
            <button className="link" onClick={() => p.onSelect(null)}>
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
            {Object.entries(sel.arrivals).map(([vid, t]) => [
              <dt key={`t${vid}`}>Araç #{vid}</dt>,
              <dd key={`d${vid}`}>{((t - sel.created) / 60).toFixed(1)} dk'da vardı</dd>,
            ])}
            <dt>Kapanış</dt>
            <dd>{sel.resolved != null && sel.resolved <= time ? fmtClock(sel.resolved) : 'Açık'}</dd>
          </dl>
        </section>
      )}

      <section>
        <h3>Öncelikli kuyruk</h3>
        {st.queue.length === 0 ? (
          <p className="muted">Kuyruk boş: her çağrıya araç atanmış.</p>
        ) : (
          <>
            <p className="muted small">
              Kritik {byPrio[0]} · Yüksek {byPrio[1]} · Orta {byPrio[2]} · Düşük {byPrio[3]}
            </p>
            <table className="data compact">
              <thead>
                <tr>
                  <th scope="col">Sıra</th>
                  <th scope="col">Çağrı</th>
                  <th scope="col">Öncelik</th>
                  <th scope="col">Oluşma</th>
                  <th scope="col">Eksik</th>
                </tr>
              </thead>
              <tbody>
                {st.queue.map((q, i) => (
                  <tr key={q.id} onClick={() => p.onSelect(q.id)}>
                    <td>{i + 1}</td>
                    <td>
                      #{q.id} {typeLabel(q.type)}
                    </td>
                    <td>{PRIORITY_LABEL[q.priority]}</td>
                    <td>{fmtClock(q.created)}</td>
                    <td>
                      {Object.entries(q.missing)
                        .map(([k, n]) => `${n} ${KIND_LABEL[k as VehicleKind]}`)
                        .join(', ')}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </>
        )}
      </section>

      <section>
        <h3>Araçlar</h3>
        <table className="data compact">
          <thead>
            <tr>
              <th scope="col">Araç</th>
              <th scope="col">Durum</th>
              <th scope="col">Son rota</th>
              <th scope="col">Olay</th>
            </tr>
          </thead>
          <tbody>
            {st.fleet.map((v) => (
              <tr key={v.id}>
                <td>
                  <span className="dot" style={{ background: KIND_COLOR[v.kind] }} />
                  {KIND_LABEL[v.kind]} #{v.id}
                </td>
                <td>{STATE_LABEL[v.state]}</td>
                <td>
                  {v.algorithm ? (
                    <>
                      {routingLabel(v.algorithm)}
                      <span className="muted"> · {v.route_m} m</span>
                    </>
                  ) : (
                    '–'
                  )}
                </td>
                <td>{v.incident ? `#${v.incident}` : '–'}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </section>

      <section>
        <h3>Olay günlüğü</h3>
        <ol className="log">
          {[...st.notes].reverse().slice(0, 5).map((n, i) => (
            <li key={`n${i}`} className="note-line">
              <time>{fmtClock(n.t)}</time>
              <span>{n.text}</span>
            </li>
          ))}
          {pb.recentEvents(time, 30).map(([t, k, vid, iid], n) => (
            <li key={`${t}-${n}`}>
              <time>{fmtClock(t)}</time>
              <span>
                {EVENT_LABEL[k]}
                {vid != null ? ` · araç #${vid}` : ''}
                {iid != null ? ` · çağrı #${iid}` : ''}
              </span>
            </li>
          ))}
        </ol>
      </section>

      <section>
        <div className="detail-head">
          <h3>Rapor</h3>
          <button className="secondary" onClick={p.onReport}>
            Raporu oluştur
          </button>
        </div>
        {p.report && (
          <dl className="summary">
            <dt>Çağrı / çözülen / bekleyen</dt>
            <dd>
              {p.report.metrics.calls} / {p.report.metrics.resolved} / {p.report.metrics.unserved}
            </dd>
            <dt>İlk varış ort. / p90</dt>
            <dd>
              {fmtMin(p.report.metrics.first_resp_mean_min)} / {fmtMin(p.report.metrics.first_resp_p90_min)} dk
            </dd>
            <dt>Tam ekip ort.</dt>
            <dd>{fmtMin(p.report.metrics.full_resp_mean_min)} dk</dd>
            <dt>Hedefte (≤{pb.trace.meta.target_response_min} dk)</dt>
            <dd>{p.report.metrics.within_target_pct == null ? '–' : `%${p.report.metrics.within_target_pct.toFixed(0)}`}</dd>
            <dt>Kritik çağrılarda hedefte</dt>
            <dd>{p.report.metrics.critical_within_target_pct == null ? '–' : `%${p.report.metrics.critical_within_target_pct.toFixed(0)}`}</dd>
            <dt>Kuyrukta bekleme ort.</dt>
            <dd>{fmtMin(p.report.metrics.queue_wait_mean_min)} dk</dd>
            <dt>Araç kullanım oranı</dt>
            <dd>{p.report.metrics.utilization_pct == null ? '–' : `%${p.report.metrics.utilization_pct.toFixed(0)}`}</dd>
            {!!p.report.metrics.transports && (
              <>
                <dt>Hastaneye nakil</dt>
                <dd>
                  {p.report.metrics.transports} hasta · çağrıdan hastaneye ort. {fmtMin(p.report.metrics.call_to_hospital_mean_min)} dk
                </dd>
                <dt>Hastanede devir sırası ort.</dt>
                <dd>{fmtMin(p.report.metrics.hospital_wait_mean_min)} dk</dd>
              </>
            )}
            {!!p.report.metrics.closure_reroutes && (
              <>
                <dt>Kapanan yol yüzünden yeni rota</dt>
                <dd>{p.report.metrics.closure_reroutes}</dd>
              </>
            )}
            {!!p.report.metrics.patrol_dispatches && (
              <>
                <dt>Devriyeden atama</dt>
                <dd>{p.report.metrics.patrol_dispatches}</dd>
              </>
            )}
            {!!(p.report.metrics.escalations || p.report.metrics.partial_starts) && (
              <>
                <dt>Büyüyen olay / eksik ekiple başlama</dt>
                <dd>
                  {p.report.metrics.escalations ?? 0} / {p.report.metrics.partial_starts ?? 0}
                </dd>
              </>
            )}
            {Object.entries(p.report.routing).map(([a, r]) => [
              <dt key={`a${a}`}>{routingLabel(a)}</dt>,
              <dd key={`b${a}`}>
                {r.trips} rota · ort. {(r.length_m / r.trips).toFixed(0)} m · {(r.compute_ms / r.trips).toFixed(2)} ms
              </dd>,
            ])}
          </dl>
        )}
      </section>
    </div>
  )
}
