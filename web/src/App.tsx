import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { engine, type SessionReport } from './engine/client'
import type { BenchmarkResult, SessionState } from './engine/types'
import { Playback } from './playback'
import type { CompareResult, Network, Overrides, PolicyInfo, ScenarioInfo, Trace, VehicleKind } from './types'
import { MapView } from './components/MapView'
import { Player } from './components/Player'
import { SimPanel } from './components/SimPanel'
import { ComparePanel } from './components/ComparePanel'
import { PerfPanel } from './components/PerfPanel'
import { KIND_COLOR, KIND_LABEL, policyName, routingLabel, scenarioLabel, HOSPITAL_COLOR, CLOSED_COLOR } from './labels'

type Tab = 'sim' | 'compare' | 'perf' | 'settings'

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

interface Opts {
  policy: string
  routing: string
  seed: number
  auto_calls: boolean
  overrides: Overrides
}

const STATIC = `${import.meta.env.BASE_URL}data`

export default function App() {
  const dark = useDark()
  const narrow = useMemo(() => window.matchMedia('(max-width: 899px)').matches, [])
  const [ready, setReady] = useState(false)
  const [scenarios, setScenarios] = useState<ScenarioInfo[]>([])
  const [policies, setPolicies] = useState<PolicyInfo[]>([])
  const [scenarioId, setScenarioId] = useState('')
  const [opts, setOpts] = useState<Opts>({ policy: 'p1', routing: 'dijkstra', seed: 0, auto_calls: true, overrides: {} })
  const [net, setNet] = useState<Network | null>(null)
  const [st, setSt] = useState<SessionState | null>(null)
  const [time, setTime] = useState(0)
  const [playing, setPlaying] = useState(false)
  const [speed, setSpeed] = useState(60)
  const [pick, setPick] = useState<[number, number] | null>(null)
  const [selected, setSelected] = useState<number | null>(null)
  const [report, setReport] = useState<SessionReport | null>(null)
  const [tab, setTab] = useState<Tab>('sim')
  const [busy, setBusy] = useState<string | null>('Python motoru yükleniyor…')
  const [error, setError] = useState<string | null>(null)

  const [compare, setCompare] = useState<CompareResult | null>(null)
  const [pair, setPair] = useState<[string, string]>(['p0', 'p1'])
  const [pairTraces, setPairTraces] = useState<Record<string, Trace>>({})
  const [cmpTime, setCmpTime] = useState(0)
  const [cmpPlaying, setCmpPlaying] = useState(false)
  const [bench, setBench] = useState<BenchmarkResult | null>(null)

  const scenario = scenarios.find((s) => s.id === scenarioId)
  const fail = (what: string) => (e: Error) => setError(`${what}: ${e.message}`)

  // 1) Python motoru, senaryolar
  useEffect(() => {
    engine
      .init()
      .then(() => Promise.all([engine.scenarios(), engine.policies()]))
      .then(([sc, po]) => {
        setScenarios(sc)
        setPolicies(po)
        const first =
          sc.find((x) => x.id === 'istanbul_cok_tipli' && x.available) ??
          sc.find((x) => x.id === 'istanbul_v1' && x.available) ??
          sc.find((x) => x.available)
        if (first) {
          setOpts((o) => ({ ...o, seed: first.seed }))
          setScenarioId(first.id)
        }
        setReady(true)
        setBusy(null)
      })
      .catch(fail('Python motoru başlatılamadı'))
  }, [])

  // 2) Senaryo, tohum veya ayarlar değişince yeni oturum
  const startSession = useCallback(
    (o: Opts) => {
      if (!scenario) return
      setPlaying(false)
      setBusy('Simülasyon hazırlanıyor…')
      engine
        .sessionNew({ scenario: scenario.id, policy: o.policy, routing: o.routing, seed: o.seed, auto_calls: o.auto_calls, overrides: o.overrides })
        .then((s) => {
          setSt(s)
          setTime(0)
          setReport(null)
          setSelected(null)
          setError(null)
        })
        .catch(fail('Simülasyon kurulamadı'))
        .finally(() => setBusy(null))
    },
    [scenario],
  )
  useEffect(() => {
    if (!ready || !scenario) return
    setNet(null)
    setCompare(null)
    setPairTraces({})
    setBench(null)
    engine.network(scenario.id).then(setNet, fail('Ağ yüklenemedi'))
    startSession({ ...opts, seed: opts.seed })
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [ready, scenario])

  const pb = useMemo(() => (net && st ? new Playback(st.trace, net) : null), [net, st])
  const end = st ? Math.max(st.duration_s, st.now) : 0

  // 3) Oynatma: ekran saati akar, motor ~5 kez/sn o saate getirilir.
  const syncing = useRef(false)
  const timeRef = useRef(0)
  timeRef.current = time
  useEffect(() => {
    if (!playing) return
    let raf = 0
    let last = performance.now()
    const tick = (now: number) => {
      const dt = (now - last) / 1000
      last = now
      setTime((t) => t + dt * speed)
      raf = requestAnimationFrame(tick)
    }
    raf = requestAnimationFrame(tick)
    const iv = setInterval(() => {
      if (syncing.current) return
      syncing.current = true
      engine
        .advanceTo(timeRef.current)
        .then((s) => {
          setSt(s)
          const done = timeRef.current >= s.end || (timeRef.current >= s.duration_s && s.stats.active_calls === 0)
          if (done) setPlaying(false)
        })
        .catch(fail('Simülasyon ilerletilemedi'))
        .finally(() => (syncing.current = false))
    }, 200)
    return () => {
      cancelAnimationFrame(raf)
      clearInterval(iv)
    }
  }, [playing, speed])

  // Komutlar: önce motoru ekrandaki saate getir, sonra işlemi yap.
  const run = async (fn: () => Promise<SessionState>, keepTime = false) => {
    setPlaying(false)
    try {
      if (st && timeRef.current > st.now) await engine.advanceTo(timeRef.current)
      const s = await fn()
      setSt(s)
      if (!keepTime) setTime(s.now)
      setError(null)
    } catch (e) {
      setError((e as Error).message)
    }
  }

  // Boşluk: oynat/duraklat
  useEffect(() => {
    const f = (e: KeyboardEvent) => {
      const t = e.target
      if (e.code === 'Space' && !(t instanceof HTMLInputElement || t instanceof HTMLSelectElement || t instanceof HTMLButtonElement)) {
        e.preventDefault()
        if (tab === 'compare') setCmpPlaying((p) => !p)
        else setPlaying((p) => !p)
      }
    }
    window.addEventListener('keydown', f)
    return () => window.removeEventListener('keydown', f)
  }, [tab])

  // 4) Karşılaştırma: önceden hesaplanmış istatistik (yoksa tarayıcıda hesapla) + iki kayıt
  const loadCompare = useCallback(
    async (computeSeeds?: number) => {
      if (!scenario) return
      setBusy(computeSeeds ? `${computeSeeds} tohum × ${policies.length} politika hesaplanıyor…` : 'Karşılaştırma yükleniyor…')
      try {
        let res: CompareResult | null = null
        const custom = Object.keys(opts.overrides).length > 0
        if (!computeSeeds && !custom) {
          const r = await fetch(`${STATIC}/${scenario.id}/compare.json`).catch(() => null)
          if (r?.ok) res = await r.json().catch(() => null) // önceden hesaplanmış dosya yoksa tarayıcıda hesapla
        }
        res ??= await engine.compare(scenario.id, policies.map((p) => p.id), computeSeeds ?? 10, opts.overrides)
        setCompare(res)
      } catch (e) {
        setError(`Karşılaştırma yüklenemedi: ${(e as Error).message}`)
      }
      setBusy(null)
    },
    [scenario, policies, opts.overrides],
  )
  useEffect(() => {
    if (tab !== 'compare' || !scenario || !ready) return
    if (!compare) loadCompare()
    const missing = pair.filter((p) => !pairTraces[p])
    if (missing.length)
      Promise.all(missing.map((p) => engine.simulate(scenario.id, p, opts.seed, opts.overrides)))
        .then((list) => setPairTraces((o) => ({ ...o, ...Object.fromEntries(list.map((t) => [t.meta.policy, t])) })))
        .catch(fail('Karşılaştırma simülasyonu çalışmadı'))
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [tab, scenario, ready, pair, compare])
  const pbA = useMemo(() => (net && pairTraces[pair[0]] ? new Playback(pairTraces[pair[0]], net) : null), [net, pairTraces, pair])
  const pbB = useMemo(() => (net && pairTraces[pair[1]] ? new Playback(pairTraces[pair[1]], net) : null), [net, pairTraces, pair])
  const cmpEnd = pbA?.end ?? 0
  useEffect(() => {
    if (!cmpPlaying) return
    let raf = 0
    let last = performance.now()
    const tick = (now: number) => {
      const dt = (now - last) / 1000
      last = now
      setCmpTime((t) => {
        const nt = t + dt * speed
        if (nt >= cmpEnd) {
          setCmpPlaying(false)
          return cmpEnd
        }
        return nt
      })
      raf = requestAnimationFrame(tick)
    }
    raf = requestAnimationFrame(tick)
    return () => cancelAnimationFrame(raf)
  }, [cmpPlaying, speed, cmpEnd])

  const runBench = (pairs: number) => {
    if (!scenario) return
    setBusy(`${pairs} rastgele rota üç algoritmayla hesaplanıyor…`)
    engine
      .benchmark(scenario.id, pairs)
      .then(setBench)
      .catch(fail('Performans testi çalışmadı'))
      .finally(() => setBusy(null))
  }

  const basemap = scenario ? scenario.network_kind !== 'grid' : false
  const synthetic = scenario?.network_kind === 'grid'
  const kinds = pb ? ([...new Set(pb.trace.vehicles.map((v) => v.kind))] as VehicleKind[]) : []
  const latlon = !synthetic
  const types = scenario?.incident_types.map((t) => t.name) ?? []

  const legend = kinds.length > 0 && (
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
          <span className="dot square" />
          İstasyon
        </span>
        {!!pb?.trace.hospitals?.length && (
          <span>
            <span className="dot square" style={{ background: HOSPITAL_COLOR }} />
            Hastane
          </span>
        )}
        {!!pb?.trace.traffic && (
          <span title="Ana caddelerin rengi o saatteki trafiği gösterir: yeşil akıcı, sarı yoğun, kırmızı çok yoğun">
            <span className="dot line" style={{ background: 'linear-gradient(90deg,#2f9e44,#f2a600,#e03131)' }} />
            Trafik
          </span>
        )}
        {!!pb?.trace.closures?.length && (
          <span>
            <span className="dot" style={{ background: CLOSED_COLOR }} />
            Kapalı yol
          </span>
        )}
        <span>
          <span className="dot" style={{ background: '#ec4647' }} />
          Araç bekleyen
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
  )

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
            <p className="muted">{scenario ? scenarioLabel(scenario.id, scenario.name) : 'Acil durum kaynak tahsisi'}</p>
          </div>
        </div>
        <nav className="tabs" aria-label="Görünümler">
          {(
            [
              ['sim', 'Simülasyon'],
              ['compare', 'Karşılaştır'],
              ['perf', 'Performans'],
              ['settings', 'Ayarlar'],
            ] as [Tab, string][]
          ).map(([id, label]) => (
            <button key={id} className={tab === id ? 'on' : ''} onClick={() => setTab(id)} aria-current={tab === id ? 'page' : undefined}>
              <TabIcon id={id} />
              <span>{label}</span>
            </button>
          ))}
        </nav>
      </header>

      <main className="stage">
        {tab === 'compare' ? (
          <>
            <div className="split">
              {[pbA, pbB].map((p, i) => (
                <div className="map-wrap" key={i}>
                  {net && <MapView net={net} playback={p} time={cmpTime} basemap={basemap} dark={dark} compact />}
                  <div className="map-badge">
                    <select
                      value={pair[i]}
                      onChange={(e) => setPair((cp) => (i === 0 ? [e.target.value, cp[1]] : [cp[0], e.target.value]))}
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
                        {p.counters(cmpTime).withinTarget}/{p.counters(cmpTime).responded} hedefte
                      </span>
                    )}
                  </div>
                </div>
              ))}
            </div>
            <Player time={cmpTime} end={cmpEnd} playing={cmpPlaying} speed={speed} onToggle={() => { if (!cmpPlaying && cmpTime >= cmpEnd) setCmpTime(0); setCmpPlaying((x) => !x) }} onSeek={setCmpTime} onSpeed={setSpeed} />
          </>
        ) : (
          <>
            <div className="map-wrap">
              {net && (
                <MapView
                  net={net}
                  playback={pb}
                  time={time}
                  basemap={basemap}
                  dark={dark}
                  onSelectIncident={setSelected}
                  onPick={latlon && tab === 'sim' ? (lon, lat) => setPick([lon, lat]) : undefined}
                  pick={pick}
                />
              )}
              {legend}
              {st && (
                <div className="map-badge">
                  {routingLabel(st.options.routing)} · {policyName(st.options.policy)}
                </div>
              )}
              {synthetic && <div className="map-warning">Sentetik test ağı: gerçek harita değil</div>}
              {pick && tab === 'sim' && (
                <QuickCall
                  pick={pick}
                  types={types}
                  onCancel={() => setPick(null)}
                  onCreate={(prio, type) => {
                    run(() => engine.addCall(pick[1], pick[0], prio, type))
                    setPick(null)
                  }}
                  onCloseRoad={(minutes) => {
                    run(() => engine.closeRoad(pick[1], pick[0], minutes))
                    setPick(null)
                  }}
                />
              )}
            </div>
            <Player
              time={time}
              end={end}
              playing={playing}
              speed={speed}
              onToggle={() => setPlaying((x) => !x)}
              onSeek={(t) => {
                setTime(t)
                if (st && t > st.now) run(() => engine.advanceTo(t), true)
              }}
              onSpeed={setSpeed}
            >
              <button className="ctl" onClick={() => run(() => engine.step())} title="Bir sonraki olaya kadar ilerlet">
                <span aria-hidden>⏭</span>
                <span>1 olay</span>
              </button>
              <button className="ctl" onClick={() => run(() => engine.advanceBy(900))} title="15 dakika ileri sar">
                <span aria-hidden>⏩</span>
                <span>15 dk</span>
              </button>
              <button className="ctl" onClick={() => run(() => engine.reset())} title="Simülasyonu sıfırla">
                <span aria-hidden>↺</span>
                <span>Sıfırla</span>
              </button>
            </Player>
          </>
        )}
      </main>

      <aside className="panel">
        {error && (
          <div className="error" role="alert">
            {error}
            <button className="link" onClick={() => setError(null)}>
              Kapat
            </button>
          </div>
        )}
        {busy && <div className="busy">{busy}</div>}
        {tab === 'sim' && st && pb && (
          <SimPanel
            st={st}
            pb={pb}
            time={time}
            policies={policies}
            types={types}
            pick={pick}
            onPick={setPick}
            latlon={latlon}
            onAddCall={(lat, lon, prio, type) => {
              run(() => engine.addCall(lat, lon, prio, type))
              setPick(null)
            }}
            onTestPoints={() => run(() => engine.addTestPoints())}
            onPolicy={(p) => {
              setOpts((o) => ({ ...o, policy: p }))
              run(() => engine.setPolicy(p), true)
            }}
            onRouting={(r) => {
              setOpts((o) => ({ ...o, routing: r }))
              run(() => engine.setRouting(r), true)
            }}
            onCloseRoad={(lat, lon, minutes) => {
              run(() => engine.closeRoad(lat, lon, minutes))
              setPick(null)
            }}
            onReopenRoad={(u, v) => run(() => engine.reopenRoad(u, v))}
            onReport={() => engine.report().then(setReport, fail('Rapor oluşturulamadı'))}
            report={report}
            selected={selected}
            onSelect={setSelected}
          />
        )}
        {tab === 'compare' && compare && (
          <>
            <ComparePanel result={compare} />
            <div className="panel-body">
              <button className="secondary" onClick={() => loadCompare(30)}>
                Tarayıcıda yeniden hesapla (30 tohum)
              </button>
            </div>
          </>
        )}
        {tab === 'perf' && <PerfPanel onRun={runBench} res={bench} busy={!!busy} network={scenario ? scenarioLabel(scenario.id, scenario.name) : ''} />}
        {tab === 'settings' && scenario && (
          <Settings
            scenarios={scenarios}
            scenario={scenario}
            opts={opts}
            onScenario={(id) => {
              const s = scenarios.find((x) => x.id === id)
              setOpts((o) => ({ ...o, seed: s?.seed ?? o.seed, overrides: {} }))
              setScenarioId(id)
            }}
            onApply={(o) => {
              setOpts(o)
              setCompare(null)
              setPairTraces({})
              startSession(o)
            }}
          />
        )}
      </aside>
    </div>
  )
}

function QuickCall({
  pick,
  types,
  onCancel,
  onCreate,
  onCloseRoad,
}: {
  pick: [number, number]
  types: string[]
  onCancel: () => void
  onCreate: (prio: number, type: string) => void
  onCloseRoad: (minutes: number | null) => void
}) {
  const [type, setType] = useState(types[0] ?? '')
  return (
    <div className="quick-call" role="dialog" aria-label="Bu konumda çağrı oluştur">
      <div className="qc-head">
        <b>Bu konumda çağrı</b>
        <span className="muted">
          {pick[1].toFixed(5)}, {pick[0].toFixed(5)}
        </span>
      </div>
      {types.length > 1 && (
        <select value={type} onChange={(e) => setType(e.target.value)} aria-label="Olay tipi">
          {types.map((t) => (
            <option key={t} value={t}>
              {t.replace(/_/g, ' ')}
            </option>
          ))}
        </select>
      )}
      <div className="qc-prio">
        {[
          [4, 'Kritik'],
          [3, 'Yüksek'],
          [2, 'Orta'],
          [1, 'Düşük'],
        ].map(([p, l]) => (
          <button key={p} className={`prio p${p}`} onClick={() => onCreate(p as number, type)}>
            {l}
          </button>
        ))}
      </div>
      <div className="qc-road">
        <span>Yolu kapat:</span>
        {[30, 60].map((m) => (
          <button key={m} className="secondary" onClick={() => onCloseRoad(m)}>
            {m} dk
          </button>
        ))}
        <button className="secondary" onClick={() => onCloseRoad(null)}>
          Süresiz
        </button>
      </div>
      <button className="link" onClick={onCancel}>
        Vazgeç
      </button>
    </div>
  )
}

function TabIcon({ id }: { id: Tab }) {
  const p = {
    sim: 'M4 6.5 9 4l6 2.5L20 4v13.5L15 20l-6-2.5L4 20zM9 4v13.5M15 6.5V20',
    compare: 'M5 20V10M12 20V4M19 20v-7',
    perf: 'M13 3 4 14h7l-1 7 9-11h-7z',
    settings: 'M4 7h10M18 7h2M4 17h4M12 17h8M16 5v4M10 15v4',
  }[id]
  return (
    <svg viewBox="0 0 24 24" width="20" height="20" aria-hidden fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
      <path d={p} />
    </svg>
  )
}

function Settings({ scenarios, scenario, opts, onScenario, onApply }: { scenarios: ScenarioInfo[]; scenario: ScenarioInfo; opts: Opts; onScenario: (id: string) => void; onApply: (o: Opts) => void }) {
  const [draft, setDraft] = useState<Opts>(opts)
  useEffect(() => setDraft(opts), [opts])
  const ov = draft.overrides
  const stations = ov.stations ?? scenario.stations.map((s) => ({ vehicles: { ...s.vehicles } }))
  const dirty = JSON.stringify(draft) !== JSON.stringify(opts)
  const setOv = (o: Overrides) => setDraft({ ...draft, overrides: { ...ov, ...o } })

  return (
    <div className="panel-body settings">
      <section>
        <h3>Senaryo</h3>
        <label>
          <span>Senaryo</span>
          <select value={scenario.id} onChange={(e) => onScenario(e.target.value)}>
            {scenarios.map((s) => (
              <option key={s.id} value={s.id} disabled={!s.available}>
                {scenarioLabel(s.id, s.name)}
                {s.available ? '' : ' (yol ağı yok)'}
              </option>
            ))}
          </select>
        </label>
        {scenario.description && <p className="muted">{scenario.description}</p>}
      </section>

      <section>
        <h3>Simülasyon</h3>
        <label>
          <span>Tohum (aynı tohum = aynı otomatik çağrılar)</span>
          <input type="number" value={draft.seed} onChange={(e) => setDraft({ ...draft, seed: Number(e.target.value) })} />
        </label>
        <label className="check">
          <input type="checkbox" checked={draft.auto_calls} onChange={(e) => setDraft({ ...draft, auto_calls: e.target.checked })} />
          <span>Otomatik çağrılar (kapalıyken yalnızca elle eklediğiniz çağrılar olur)</span>
        </label>
        <label>
          <span>Çağrı yoğunluğu: {(ov.arrival_scale ?? 1).toFixed(1)}×</span>
          <input type="range" min={0.5} max={3} step={0.1} value={ov.arrival_scale ?? 1} onChange={(e) => setOv({ arrival_scale: Number(e.target.value) })} />
        </label>
        {(scenario.traffic || scenario.network_kind !== 'grid') && (
          <label>
            <span>Trafik</span>
            <select
              value={ov.traffic === undefined ? (scenario.traffic ? String(scenario.traffic.start_hour) : 'off') : ov.traffic === null ? 'off' : String(ov.traffic)}
              onChange={(e) => setOv({ traffic: e.target.value === 'off' ? null : Number(e.target.value) })}
            >
              <option value="off">Trafik yok (serbest akış)</option>
              {Array.from({ length: 24 }, (_, h) => (
                <option key={h} value={h}>
                  {String(h).padStart(2, '0')}:00'da başla
                  {h === 7 ? ' (sabah zirvesi)' : h === 17 ? ' (akşam zirvesi)' : h === 12 ? ' (öğlen)' : h === 2 ? ' (gece)' : ''}
                </option>
              ))}
            </select>
          </label>
        )}
        <label>
          <span>Süre (saat)</span>
          <input type="number" min={1} max={24} value={ov.duration_h ?? scenario.duration_h} onChange={(e) => setOv({ duration_h: Number(e.target.value) })} />
        </label>
      </section>

      <section>
        <h3>İstasyonlar ve araçlar</h3>
        {scenario.network_kind !== 'grid' && (
          <p className="hint">
            "OSM" etiketli istasyonlar OpenStreetMap'teki gerçek tesislerdir.
            {scenario.stations.some((s) => !s.source) && ' "Örnek" etiketliler gerçek adres değildir.'}
          </p>
        )}
        <table className="stations">
          <tbody>
            {scenario.stations.map((s, i) => (
              <tr key={i}>
                <th scope="row">
                  {s.name}{' '}
                  {scenario.network_kind !== 'grid' &&
                    (s.source ? (
                      <a className="tag real" href={`https://www.openstreetmap.org/${s.source.replace(/^osm:/, '')}`} target="_blank" rel="noreferrer">OSM</a>
                    ) : (
                      <span className="tag">Örnek</span>
                    ))}
                </th>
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
                          setOv({ stations: next })
                        }}
                      />
                    </label>
                  </td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </section>

      <div className="actions">
        <button className="primary" disabled={!dirty} onClick={() => onApply(draft)}>
          Uygula ve yeniden başlat
        </button>
        <button className="link" onClick={() => onApply({ ...draft, overrides: {}, seed: scenario.seed, auto_calls: true })}>
          Varsayılana dön
        </button>
      </div>
    </div>
  )
}
