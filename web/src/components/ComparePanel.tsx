import { useState } from 'react'
import type { CompareResult } from '../types'
import { policyColor, policyName } from '../labels'

interface Props {
  result: CompareResult
}

// Yüksek olması iyi olan metrikler (açıklama metni için).
const HIGHER_BETTER = new Set(['within_target_pct', 'critical_within_target_pct'])
const NEUTRAL = new Set(['utilization_pct'])

const fmt = (x: number | null | undefined, d = 2) => (x == null ? '–' : x.toFixed(d))

function MetricRow({ result, field, label }: { result: CompareResult; field: string; label: string }) {
  const [hover, setHover] = useState<string | null>(null)
  const ps = result.policies
  const vals = ps.map((p) => result.summary[p]?.[field]).filter((v) => v?.mean != null) as { mean: number | null; ci: number | null }[]
  const lo = Math.min(...vals.map((v) => (v.mean ?? 0) - (v.ci ?? 0)))
  const hi = Math.max(...vals.map((v) => (v.mean ?? 0) + (v.ci ?? 0)))
  if (!vals.length || !Number.isFinite(lo)) return null
  const pad = (hi - lo) * 0.15 || Math.abs(hi) * 0.1 || 1
  const x0 = Math.max(0, lo - pad)
  const x1 = hi + pad
  const W = 100
  const sx = (x: number) => ((x - x0) / (x1 - x0)) * W
  const rowH = 22
  const unit = field.endsWith('_pct') ? '%' : field.endsWith('_ms_mean') ? ' ms' : ' dk'
  return (
    <figure className="metric">
      <figcaption>
        {label}
        <span className="muted">{NEUTRAL.has(field) ? '' : HIGHER_BETTER.has(field) ? ' · yüksek iyi' : ' · düşük iyi'}</span>
      </figcaption>
      <div className="metric-plot" style={{ height: ps.length * rowH }}>
        {ps.map((p, i) => {
          const v = result.summary[p]?.[field]
          if (!v || v.mean == null) return null
          const ci = v.ci ?? 0
          const top = i * rowH + rowH / 2
          return (
            <div
              key={p}
              className="metric-row"
              style={{ top: i * rowH, height: rowH }}
              onMouseEnter={() => setHover(p)}
              onMouseLeave={() => setHover(null)}
              onFocus={() => setHover(p)}
              onBlur={() => setHover(null)}
              tabIndex={0}
              aria-label={`${policyName(p)}: ${fmt(v.mean)}${unit}, %95 GA ±${fmt(ci)}`}
            >
              <span className="whisker" style={{ left: `${sx(v.mean - ci)}%`, width: `${sx(v.mean + ci) - sx(v.mean - ci)}%`, top: rowH / 2 - 1, background: policyColor(p) }} />
              <span className="mdot" style={{ left: `${sx(v.mean)}%`, top: top - i * rowH - 5, background: policyColor(p) }} />
              {hover === p && (
                <span className="tooltip" role="tooltip" style={{ left: `${Math.min(sx(v.mean), 60)}%` }}>
                  <b>{policyName(p)}</b>
                  <br />
                  Ortalama {fmt(v.mean)}
                  {unit}
                  <br />
                  %95 GA [{fmt(v.mean - ci)}, {fmt(v.mean + ci)}]
                </span>
              )}
            </div>
          )
        })}
      </div>
      <div className="metric-labels" style={{ height: ps.length * rowH }}>
        {ps.map((p) => (
          <span key={p} style={{ height: rowH }}>
            {p.toUpperCase()}
          </span>
        ))}
      </div>
      <div className="metric-values" style={{ height: ps.length * rowH }}>
        {ps.map((p) => {
          const v = result.summary[p]?.[field]
          return (
            <span key={p} style={{ height: rowH }}>
              {fmt(v?.mean, field.endsWith('_pct') ? 1 : 2)}
              {v?.mean != null ? unit : ''}
            </span>
          )
        })}
      </div>
    </figure>
  )
}

export function ComparePanel({ result }: Props) {
  const [table, setTable] = useState(false)
  const fieldLabel = Object.fromEntries(result.fields.map((f) => [f.id, f.label]))
  return (
    <div className="compare">
      <div className="compare-head">
        <p className="muted">
          {result.seeds} tohum (aynı çağrı dizileri), nokta = ortalama, çizgi = %95 güven aralığı.
        </p>
        <div className="legend" aria-label="Politikalar">
          {result.policies.map((p) => (
            <span key={p}>
              <span className="dot" style={{ background: policyColor(p) }} />
              {policyName(p)}
            </span>
          ))}
        </div>
        <button className="link" onClick={() => setTable((x) => !x)}>
          {table ? 'Grafik görünümü' : 'Tablo görünümü'}
        </button>
      </div>

      {table ? (
        <div className="table-wrap">
          <table className="data">
            <thead>
              <tr>
                <th scope="col">Metrik</th>
                {result.policies.map((p) => (
                  <th scope="col" key={p}>
                    {policyName(p)}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {result.fields.map((f) => (
                <tr key={f.id}>
                  <th scope="row">{f.label}</th>
                  {result.policies.map((p) => {
                    const v = result.summary[p]?.[f.id]
                    return (
                      <td key={p}>
                        {fmt(v?.mean)}
                        {v?.ci != null && <span className="muted"> ± {fmt(v.ci)}</span>}
                      </td>
                    )
                  })}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : (
        <div className="metrics-grid">
          {result.fields.map((f) => (
            <MetricRow key={f.id} result={result} field={f.id} label={f.label} />
          ))}
        </div>
      )}

      {result.tests.length > 0 && (
        <section>
          <h3>Eşleştirilmiş Wilcoxon testi</h3>
          <ul className="tests">
            {result.tests
              .filter((t) => result.policies.includes(t.other))
              .map((t) => (
                <li key={`${t.other}-${t.field}`}>
                  <b>
                    {t.other.toUpperCase()} − {t.base.toUpperCase()}
                  </b>{' '}
                  {fieldLabel[t.field]}: {t.mean_diff == null ? '–' : `${t.mean_diff > 0 ? '+' : ''}${t.mean_diff.toFixed(2)}`}{' '}
                  <span className={t.p_value != null && t.p_value < 0.05 ? 'sig' : 'muted'}>
                    {t.p_value == null
                      ? '(p hesaplanamadı)'
                      : `(p ${t.p_value < 0.001 ? '< 0.001' : `= ${t.p_value.toFixed(3)}`}, ${t.p_value < 0.05 ? 'anlamlı' : 'anlamlı değil'})`}
                  </span>
                </li>
              ))}
          </ul>
        </section>
      )}
    </div>
  )
}
