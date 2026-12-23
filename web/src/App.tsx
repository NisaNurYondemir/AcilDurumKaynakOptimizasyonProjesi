import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { detectSource, type DataSource } from './data'
import { Playback } from './playback'
import type { CompareResult, Network, Overrides, PolicyInfo, ScenarioInfo, Trace, VehicleKind } from './types'
import { MapView } from './components/MapView'
import { Player } from './components/Player'
import { LivePanel } from './components/LivePanel'
import { ComparePanel } from './components/ComparePanel'
import { KIND_COLOR, KIND_LABEL, policyColor, policyName } from './labels'

type Tab = 'play' | 'compare' | 'settings'

function useDark() {
  const q = '(prefers-color-scheme: dark)'
  const [dark, setDark] = useState(() => window.matchMedia(q).matches)
  useEffect(() => {
    const m = window.matchMedia(q)
    const f = () => setDark(m.matches)
    m.addEventListener('change', f)
    return () => m.removeEventListener('change', f)
  }, [])
  return dark
}

export default function App() {
  const dark = useDark()
  const narrow = useMemo(() => window.matchMedia('(max-width: 899px)').matches, [])
  const [src, setSrc] = useState<DataSource | null>(null)
  const [scenarios, setScenarios] = useState<ScenarioInfo[]>([])
  const [policies, setPolicies] = useState<PolicyInfo[]>([])
  const [scenarioId, setScenarioId] = useState<string>('')
  const [policy, setPolicy] = useState('p1')
  const [seed, setSeed] = useState<number | null>(null)
  const [overrides, setOverrides] = useState<Overrides>({})
  const [nSeeds, setNSeeds] = useState(10)

  const [net, setNet] = useState<Network | null>(null)
  const [traces, setTraces] = useState<Record<string, Trace>>({})
  const [compare, setCompare] = useState<CompareResult | null>(null)
  const [comparePair, setComparePair] = useState<[string, string]>(['p0', 'p1'])

  const [tab, setTab] = useState<Tab>('play')
  const [time, setTime] = useState(0)
  const [playing, setPlaying] = useState(false)
  const [speed, setSpeed] = useState(60)
  const [selected, setSelected] = useState<number | null>(null)
  const [busy, setBusy] = useState<string | null>('Veri kaynağı aranıyor…')
  const [error, setError] = useState<string | null>(null)

  const scenario = scenarios.find((s) => s.id === scenarioId)
  const live = src?.mode === 'live'

  // 1) Kaynak, senaryo ve politika listesi
  useEffect(() => {
    detectSource().then(async (s) => {
      setSrc(s)
      try {
        const [sc, po] = await Promise.all([s.scenarios(), s.policies()])
        setScenarios(sc)
        setPolicies(po)
        const first = sc.find((x) => x.id === 'demo_cok_tipli' && x.available) ?? sc.find((x) => x.available)
        if (first) setScenarioId(first.id)
        if (po.length) {
          setPolicy(po.some((p) => p.id === 'p1') ? 'p1' : po[0].id)
          setComparePair([po[0].id, po[po.length > 1 ? 1 : 0].id])
        }
      } catch (e) {
        setError(`Veri yüklenemedi: ${(e as Error).message}`)
      }
      setBusy(null)
    })
  }, [])

  // 2) Senaryo değişince ağ ve varsayılan tohum
  useEffect(() => {
    if (!src || !scenario) return
    setNet(null)
    setTraces({})
    setCompare(null)
    setOverrides({})
    setSeed(scenario.trace_seeds?.[0] ?? scenario.seed)
    src.network(scenario.id).then(setNet, (e) => setError(`Ağ yüklenemedi: ${e.message}`))
  }, [src, scenario])

  // 3) Gereken kayıtları yükle (oynatılan politika + karşılaştırma çifti)
  const needed = useMemo(() => [...new Set([policy, ...comparePair])], [policy, comparePair])
  const traceKey = `${scenarioId}|${seed}|${JSON.stringify(overrides)}`
  const loadedKey = useRef('')
  useEffect(() => {
    if (!src || !scenario || seed == null || !net) return
    let have: Record<string, Trace> = traces
    if (loadedKey.current !== traceKey) {
      loadedKey.current = traceKey
      have = {}
      setTraces({})
    }
    const missing = needed.filter((p) => !have[p])
    if (!missing.length) return
    setBusy('Simülasyon hazırlanıyor…')
    Promise.all(missing.map((p) => src.trace(scenario.id, p, seed, live ? overrides : undefined)))
      .then((list) => {
        if (loadedKey.current !== traceKey) return
        setTraces((old) => ({ ...old, ...Object.fromEntries(list.map((t) => [t.meta.policy, t])) }))
        setError(null)
      })
      .catch((e) => setError(`Simülasyon yüklenemedi: ${e.message}`))
      .finally(() => setBusy(null))
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [src, scenario, seed, net, needed, traceKey])

  // 4) Karşılaştırma sekmesi açılınca istatistikleri getir
  const runCompare = useCallback(() => {
    if (!src || !scenario) return
    setBusy('Politikalar karşılaştırılıyor…')
    src
      .compare(scenario.id, policies.map((p) => p.id), nSeeds, live ? overrides : undefined)
      .then(setCompare)
      .catch((e) => setError(`Karşılaştırma yüklenemedi: ${e.message}`))
      .finally(() => setBusy(null))
  }, [src, scenario, policies, nSeeds, overrides, live])
  useEffect(() => {
    if (tab === 'compare' && !compare) runCompare()
  }, [tab, compare, runCompare])

  const pb = useMemo(() => (net && traces[policy] ? new Playback(traces[policy], net) : null), [net, traces, policy])
  const pbA = useMemo(() => (net && traces[comparePair[0]] ? new Playback(traces[comparePair[0]], net) : null), [net, traces, comparePair])
  const pbB = useMemo(() => (net && traces[comparePair[1]] ? new Playback(traces[comparePair[1]], net) : null), [net, traces, comparePair])
  const end = pb?.end ?? (scenario?.duration_h ?? 0) * 3600

  // Oynatma döngüsü
  useEffect(() => {
    if (!playing) return
    let raf = 0
    let last = performance.now()
    const step = (now: number) => {
      const dt = (now - last) / 1000
      last = now
      setTime((t) => {
        const nt = t + dt * speed
        if (nt >= end) {
          setPlaying(false)
          return end
        }
        return nt
      })
      raf = requestAnimationFrame(step)
    }
    raf = requestAnimationFrame(step)
    return () => cancelAnimationFrame(raf)
  }, [playing, speed, end])

  // Boşluk tuşu: oynat/duraklat
  useEffect(() => {
    const f = (e: KeyboardEvent) => {
      if (e.code === 'Space' && !(e.target instanceof HTMLInputElement || e.target instanceof HTMLSelectElement || e.target instanceof HTMLButtonElement)) {
        e.preventDefault()
        setPlaying((p) => !p)
      }
    }
    window.addEventListener('keydown', f)
    return () => window.removeEventListener('keydown', f)
  }, [])

  const basemap = scenario ? scenario.network_kind !== 'grid' : false
  const kinds = pb ? ([...new Set(pb.trace.vehicles.map((v) => v.kind))] as VehicleKind[]) : []
  const togglePlay = () => {
    if (!playing && time >= end) setTime(0)
    setPlaying((p) => !p)
  }

  return (
    <div className={`app tab-${tab}`}>
      <header className="top">
        <div className="brand">
          <svg viewBox="0 0 32 32" width="26" height="26" aria-hidden>
            <rect width="32" height="32" rx="8" fill="#ec4647" />
            <path d="M13 7h6v6h6v6h-6v6h-6v-6H7v-6h6z" fill="#fff" />
          </svg>
          <div>
            <h1>Acil Dispatch</h1>
            <p className="muted">{scenario ? scenario.name : 'Acil durum kaynak tahsisi'}</p>
          </div>
        </div>
        <nav className="tabs" aria-label="Görünümler">
          {(
            [
              ['play', 'Simülasyon'],
              ['compare', 'Karşılaştır'],
              ['settings', 'Ayarlar'],
            ] as [Tab, string][]
          ).map(([id, label]) => (
            <button key={id} className={tab === id ? 'on' : ''} onClick={() => setTab(id)} aria-current={tab === id ? 'page' : undefined}>
              <TabIcon id={id} />
              <span>{label}</span>
            </button>
          ))}
        </nav>
        {src && (
          <span className={`mode ${src.mode}`} title={live ? 'Python API bağlı: her ayar yeni simülasyon çalıştırır' : 'Önceden hesaplanmış senaryolar'}>
            {live ? 'Canlı' : 'Demo'}
          </span>
        )}
      </header>

      <main className="stage">
        {tab !== 'compare' ? (
          <div className="map-wrap">
            {net && <MapView net={net} playback={pb} time={time} basemap={basemap} dark={dark} onSelectIncident={setSelected} />}
            {kinds.length > 0 && (
              <details className="map-legend" open={!narrow}>
                <summary>Lejant</summary>
                <div className="items">
                  {kinds.map((k) => (
                    <span key={k}>
                      <span className="dot" style={{ background: KIND_COLOR[k] }} />
                      {KIND_LABEL[k]}
                    </span>
                  ))}
                  <span>
                    <span className="dot ring" />
                    İstasyon
                  </span>
                  <span>
                    <span className="dot" style={{ background: '#ec4647' }} />
                    Bekleyen olay
                  </span>
                  <span>
                    <span className="dot" style={{ background: '#f2a600' }} />
                    Araç yolda
                  </span>
                  <span>
                    <span className="dot" style={{ background: '#6a4ce2' }} />
                    Ekip olay yerinde
                  </span>
                </div>
              </details>
            )}
            {pb && (
              <div className="map-badge">
                <span className="dot" style={{ background: policyColor(policy) }} />
                {policyName(policy)} · tohum {seed}
              </div>
            )}
          </div>
        ) : (
          <div className="split">
            {[pbA, pbB].map((p, i) => (
              <div className="map-wrap" key={i}>
                {net && <MapView net={net} playback={p} time={time} basemap={basemap} dark={dark} compact />}
                <div className="map-badge">
                  <select
                    value={comparePair[i]}
                    onChange={(e) => setComparePair((cp) => (i === 0 ? [e.target.value, cp[1]] : [cp[0], e.target.value]))}
                    aria-label={`${i + 1}. haritanın politikası`}
                  >
                    {policies.map((po) => (
                      <option key={po.id} value={po.id}>
                        {policyName(po.id)}
                      </option>
                    ))}
                  </select>
                  {p && (
                    <span className="muted">
                      {p.counters(time).withinTarget}/{p.counters(time).responded} hedefte
                    </span>
                  )}
                </div>
              </div>
            ))}
          </div>
        )}
        <Player time={time} end={end} playing={playing} speed={speed} onToggle={togglePlay} onSeek={(t) => setTime(t)} onSpeed={setSpeed} />
      </main>

      <aside className="panel">
        {error && (
          <div className="error" role="alert">
            {error}
          </div>
        )}
        {busy && <div className="busy">{busy}</div>}
        {tab === 'play' && pb && <LivePanel pb={pb} time={time} selected={selected} onSelect={setSelected} />}
        {tab === 'compare' && compare && <ComparePanel result={compare} />}
        {tab === 'settings' && scenario && (
          <Settings
            live={live}
            scenarios={scenarios}
            scenario={scenario}
            policies={policies}
            policy={policy}
            seed={seed}
            nSeeds={nSeeds}
            overrides={overrides}
            onScenario={(id) => {
              setScenarioId(id)
              setTime(0)
              setPlaying(false)
            }}
            onPolicy={setPolicy}
            onSeed={(s) => {
              setSeed(s)
              setTime(0)
            }}
            onNSeeds={(n) => {
              setNSeeds(n)
              setCompare(null)
            }}
            onOverrides={(o) => {
              setOverrides(o)
              setCompare(null)
              setTime(0)
            }}
          />
        )}
      </aside>
    </div>
  )
}

function TabIcon({ id }: { id: Tab }) {
  const p = {
    play: 'M4 6.5 9 4l6 2.5L20 4v13.5L15 20l-6-2.5L4 20zM9 4v13.5M15 6.5V20',
    compare: 'M5 20V10M12 20V4M19 20v-7',
    settings: 'M4 7h10M18 7h2M4 17h4M12 17h8M16 5v4M10 15v4',
  }[id]
  return (
    <svg viewBox="0 0 24 24" width="20" height="20" aria-hidden fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
      <path d={p} />
    </svg>
  )
}

interface SettingsProps {
  live: boolean
  scenarios: ScenarioInfo[]
  scenario: ScenarioInfo
  policies: PolicyInfo[]
  policy: string
  seed: number | null
  nSeeds: number
  overrides: Overrides
  onScenario: (id: string) => void
  onPolicy: (p: string) => void
  onSeed: (s: number) => void
  onNSeeds: (n: number) => void
  onOverrides: (o: Overrides) => void
}

function Settings(props: SettingsProps) {
  const { live, scenarios, scenario, policies, policy, seed, overrides } = props
  const [draft, setDraft] = useState<Overrides>(overrides)
  useEffect(() => setDraft(overrides), [overrides])
  const stations = draft.stations ?? scenario.stations.map((s) => ({ vehicles: { ...s.vehicles } }))
  const dirty = JSON.stringify(draft) !== JSON.stringify(overrides)

  return (
    <div className="panel-body settings">
      <section>
        <h3>Senaryo</h3>
        <label>
          <span>Senaryo</span>
          <select value={scenario.id} onChange={(e) => props.onScenario(e.target.value)}>
            {scenarios.map((s) => (
              <option key={s.id} value={s.id} disabled={!s.available}>
                {s.name}
                {s.available ? '' : ' (ağ önbelleği yok)'}
              </option>
            ))}
          </select>
        </label>
        {scenario.description && <p className="muted">{scenario.description}</p>}
        <label>
          <span>Oynatılan politika</span>
          <select value={policy} onChange={(e) => props.onPolicy(e.target.value)}>
            {policies.map((p) => (
              <option key={p.id} value={p.id}>
                {policyName(p.id)} · {p.description}
              </option>
            ))}
          </select>
        </label>
        <label>
          <span>Tohum</span>
          {live ? (
            <input type="number" value={seed ?? ''} onChange={(e) => e.target.value && props.onSeed(Number(e.target.value))} />
          ) : (
            <select value={seed ?? ''} onChange={(e) => props.onSeed(Number(e.target.value))}>
              {(scenario.trace_seeds ?? [scenario.seed]).map((s) => (
                <option key={s} value={s}>
                  {s}
                </option>
              ))}
            </select>
          )}
        </label>
      </section>

      <section>
        <h3>Olay tipleri</h3>
        <ul className="types">
          {scenario.incident_types.map((t) => (
            <li key={t.name}>
              <b>{t.name.replace(/_/g, ' ')}</b>
              <span className="muted">
                {Object.entries(t.requirements)
                  .map(([k, n]) => `${n} ${KIND_LABEL[k as VehicleKind] ?? k}`)
                  .join(' + ')}
              </span>
            </li>
          ))}
        </ul>
      </section>

      <section>
        <h3>Kaynaklar ve yoğunluk</h3>
        {!live && (
          <p className="note">
            Bu demo önceden hesaplanmış senaryolarla çalışıyor. Ayarları değiştirmek için Python API'yi çalıştırın:{' '}
            <code>uvicorn acil_dispatch.web.api:app</code>
          </p>
        )}
        <fieldset disabled={!live}>
          <label>
            <span>Çağrı yoğunluğu: {(draft.arrival_scale ?? 1).toFixed(1)}×</span>
            <input
              type="range"
              min={0.5}
              max={3}
              step={0.1}
              value={draft.arrival_scale ?? 1}
              onChange={(e) => setDraft({ ...draft, arrival_scale: Number(e.target.value) })}
            />
          </label>
          <label>
            <span>Süre (saat)</span>
            <input
              type="number"
              min={1}
              max={24}
              value={draft.duration_h ?? scenario.duration_h}
              onChange={(e) => setDraft({ ...draft, duration_h: Number(e.target.value) })}
            />
          </label>
          <table className="stations">
            <tbody>
              {scenario.stations.map((s, i) => (
                <tr key={i}>
                  <th scope="row">{s.name}</th>
                  {Object.keys(s.vehicles).map((k) => (
                    <td key={k}>
                      <label className="inline">
                        <span className="dot" style={{ background: KIND_COLOR[k as VehicleKind] }} />
                        <input
                          type="number"
                          min={0}
                          max={20}
                          aria-label={`${s.name} ${KIND_LABEL[k as VehicleKind]} sayısı`}
                          value={stations[i].vehicles[k] ?? 0}
                          onChange={(e) => {
                            const next = stations.map((x, j) => (j === i ? { vehicles: { ...x.vehicles, [k]: Number(e.target.value) } } : x))
                            setDraft({ ...draft, stations: next })
                          }}
                        />
                      </label>
                    </td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
          <label>
            <span>Karşılaştırmada tohum sayısı</span>
            <input type="number" min={2} max={50} value={props.nSeeds} onChange={(e) => props.onNSeeds(Number(e.target.value))} />
          </label>
          <div className="actions">
            <button className="primary" disabled={!dirty} onClick={() => props.onOverrides(draft)}>
              Simülasyonu çalıştır
            </button>
            <button className="link" onClick={() => props.onOverrides({})}>
              Varsayılana dön
            </button>
          </div>
        </fieldset>
      </section>
    </div>
  )
}
