import { useState } from 'react'
import type { BenchmarkResult, Summ } from '../engine/types'
import { routingLabel } from '../labels'
import { numText, numValue } from '../numbers'

// Algoritma renkleri: kategorik paletin ilk üç yuvası, varlığa sabit.
const ALGO_COLOR: Record<string, string> = { dijkstra: '#257de0', astar: '#f47230', greedy: '#00b894' }
const ALGOS = ['dijkstra', 'astar', 'greedy']

const METRICS: { key: 'ms' | 'dist_m' | 'mem_kb' | 'expanded' | 'ratio'; label: string; unit: string; digits: number; note?: string }[] = [
  { key: 'ms', label: 'Ortalama yürütme süresi', unit: 'ms', digits: 3 },
  { key: 'dist_m', label: 'Ortalama rota mesafesi', unit: 'm', digits: 0 },
  { key: 'mem_kb', label: 'Ortalama en yüksek bellek', unit: 'KB', digits: 1, note: 'Süreden ayrı bir geçişte ölçülür.' },
  { key: 'expanded', label: 'Genişletilen düğüm', unit: '', digits: 0, note: 'Kuyruktan çıkarılıp gerçekten açılan düğüm sayısı.' },
  { key: 'ratio', label: 'Rota süresi / en kısa rota', unit: '×', digits: 3, note: '1,000 = optimal. Greedy optimal olmayabilir.' },
]

function Bars({ res, metric }: { res: BenchmarkResult; metric: (typeof METRICS)[number] }) {
  const [hover, setHover] = useState<string | null>(null)
  const vals = ALGOS.map((a) => res.algorithms[a]?.[metric.key] as Summ)
  const max = Math.max(...vals.map((v) => (v?.mean ?? 0) + (v?.ci ?? 0))) || 1
  return (
    <figure className="bars">
      <figcaption>
        {metric.label}
        {metric.unit && <span className="muted"> ({metric.unit})</span>}
      </figcaption>
      <div className="bar-plot">
        {ALGOS.map((a, i) => {
          const v = vals[i]
          if (!v || v.mean == null) return null
          const h = (v.mean / max) * 100
          const ci = v.ci ?? 0
          return (
            <div
              key={a}
              className="bar-col"
              onMouseEnter={() => setHover(a)}
              onMouseLeave={() => setHover(null)}
              tabIndex={0}
              aria-label={`${routingLabel(a)}: ${v.mean.toFixed(metric.digits)} ${metric.unit}`}
            >
              <span className="bar-val">{v.mean.toFixed(metric.digits)}</span>
              <div className="bar-area">
                <span className="bar" style={{ height: `${h}%`, background: ALGO_COLOR[a] }} />
                {ci > 0 && (
                  <span
                    className="bar-ci"
                    style={{ bottom: `${((v.mean - ci) / max) * 100}%`, height: `${((2 * ci) / max) * 100}%` }}
                  />
                )}
              </div>
              <span className="bar-label">{routingLabel(a).replace(' (açgözlü)', '')}</span>
              {hover === a && (
                <span className="tooltip" role="tooltip">
                  <b>{routingLabel(a)}</b>
                  <br />
                  {v.mean.toFixed(metric.digits)} {metric.unit}
                  {ci > 0 && (
                    <>
                      <br />
                      %95 GA ± {ci.toFixed(metric.digits)}
                    </>
                  )}
                </span>
              )}
            </div>
          )
        })}
      </div>
      {metric.note && <p className="muted small">{metric.note}</p>}
    </figure>
  )
}

export function PerfPanel({ onRun, res, busy, network }: { onRun: (pairs: number) => void; res: BenchmarkResult | null; busy: boolean; network: string }) {
  const [pairs, setPairs] = useState(50)
  const [table, setTable] = useState(false)
  const valid = Number.isInteger(pairs) && pairs >= 5 && pairs <= 500
  return (
    <div className="perf">
      <section className="perf-head">
        <div>
          <h2>Rota algoritması performans testi</h2>
          <p className="muted">
            {network} üzerinde rastgele başlangıç ve hedef çiftleri seçilir. Her çiftte Dijkstra, A* ve Greedy aynı rotayı arar. v1'deki gibi varsayılan
            50 denemedir.
          </p>
        </div>
        <div className="actions">
          <label className="inline">
            <span>Deneme</span>
            <input type="number" min={5} max={500} value={numText(pairs)} onChange={(e) => setPairs(numValue(e.target.value))} />
          </label>
          <button className="primary" disabled={busy || !valid} onClick={() => onRun(pairs)}>
            {busy ? 'Çalışıyor…' : 'Testi çalıştır'}
          </button>
          {!valid && <span className="field-error">Deneme sayısı 5 ile 500 arasında bir tam sayı olmalı.</span>}
        </div>
      </section>
      {res && (
        <>
          <div className="compare-head">
            <p className="muted">
              {res.nodes} düğüm, {res.edges} kenar, {res.pairs} deneme. Çubuk = ortalama, çizgi = %95 güven aralığı. Süreler bu cihazın tarayıcısında ölçüldü.
            </p>
            <button className="link" onClick={() => setTable((x) => !x)}>
              {table ? 'Grafik görünümü' : 'Tablo görünümü'}
            </button>
          </div>
          {table ? (
            <div className="table-wrap">
              <table className="data">
                <thead>
                  <tr>
                    <th scope="col">Ölçü</th>
                    {ALGOS.map((a) => (
                      <th scope="col" key={a}>
                        {routingLabel(a)}
                      </th>
                    ))}
                  </tr>
                </thead>
                <tbody>
                  {METRICS.map((m) => (
                    <tr key={m.key}>
                      <th scope="row">
                        {m.label} {m.unit && `(${m.unit})`}
                      </th>
                      {ALGOS.map((a) => {
                        const v = res.algorithms[a][m.key]
                        return (
                          <td key={a}>
                            {v.mean == null ? '–' : v.mean.toFixed(m.digits)}
                            {v.ci != null && <span className="muted"> ± {v.ci.toFixed(m.digits)}</span>}
                          </td>
                        )
                      })}
                    </tr>
                  ))}
                  <tr>
                    <th scope="row">En kötü süre oranı</th>
                    {ALGOS.map((a) => (
                      <td key={a}>{res.algorithms[a].ratio_max?.toFixed(3) ?? '–'}</td>
                    ))}
                  </tr>
                  <tr>
                    <th scope="row">Rota bulma başarısı (%)</th>
                    {ALGOS.map((a) => (
                      <td key={a}>{res.algorithms[a].success_pct.toFixed(0)}</td>
                    ))}
                  </tr>
                </tbody>
              </table>
            </div>
          ) : (
            <div className="bars-grid">
              {METRICS.map((m) => (
                <Bars key={m.key} res={res} metric={m} />
              ))}
            </div>
          )}
        </>
      )}
    </div>
  )
}
