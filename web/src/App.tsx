import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { Cancelled, engine, type CompareJob, type SessionReport } from './engine/client'
import { Clock } from './clock'
import { numText, numValue } from './numbers'
import type { BenchmarkResult, SessionState } from './engine/types'
import { Playback } from './playback'
import type { CompareResult, Network, Overrides, PolicyInfo, ScenarioInfo, Trace, VehicleKind } from './types'
import { MapView } from './components/MapView'
import { Player } from './components/Player'
import { SimPanel } from './components/SimPanel'
import { ComparePanel } from './components/ComparePanel'
import { PerfPanel } from './components/PerfPanel'
import { KIND_COLOR, KIND_LABEL, policyName, routingLabel, scenarioLabel, typeLabel, HOSPITAL_COLOR, CLOSED_COLOR } from './labels'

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

// Panel ve saat yazısı oynatırken bu aralıkla yenilenir; harita saate doğrudan bağlıdır.
const PANEL_MS = 120

/** Senaryonun kendi değerine eşit ayarlar "değiştirilmiş" sayılmaz. */
function normalize(o: Overrides, sc: ScenarioInfo): Overrides {
  const out = { ...o }
  if (out.arrival_scale === 1) delete out.arrival_scale
  if (out.duration_h === sc.duration_h) delete out.duration_h
  if (out.traffic !== undefined && out.traffic === (sc.traffic?.start_hour ?? null)) delete out.traffic
  const same = (a: Record<string, number>, b: Record<string, number>) => Object.keys({ ...a, ...b }).every((k) => (a[k] ?? 0) === (b[k] ?? 0))
  if (out.stations?.every((x, i) => same(x.vehicles, sc.stations[i].vehicles))) delete out.stations
  return out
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
  // Saat: harita ``clock``a abonedir, paneller ``time`` durumundan çizilir.
  const [clock] = useState(() => new Clock())
  const [time, setPanelTime] = useState(0)
  const setTime = useCallback(
    (t: number) => {
      clock.set(t)
      setPanelTime(t)
    },
    [clock],
  )
  const [playing, setPlaying] = useState(false)
  const [speed, setSpeed] = useState(60)
  const [pick, setPick] = useState<[number, number] | null>(null)
  const [selected, setSelected] = useState<number | null>(null)
  const [report, setReport] = useState<(SessionReport & { at: number }) | null>(null)
  const [tab, setTab] = useState<Tab>('sim')
  const [busy, setBusy] = useState<string | null>('Python motoru yükleniyor…')
  const [error, setError] = useState<string | null>(null)
  const [notice, setNotice] = useState<string | null>(null)
  const [bootFailed, setBootFailed] = useState(false)
  const [attempt, setAttempt] = useState(0)
  // Senaryo ya da ayar her değiştiğinde artar. Eski döneme ait geç gelen
  // yanıtlar (karşılaştırma, kayıt, ağ) yeni senaryoya yazılmaz.
  const epoch = useRef(0)

  const [compare, setCompare] = useState<CompareResult | null>(null)
  const [pair, setPair] = useState<[string, string]>(['p0', 'p1'])
  const [pairTraces, setPairTraces] = useState<Record<string, Trace>>({})
  const [cmpClock] = useState(() => new Clock())
  const [cmpTime, setCmpPanelTime] = useState(0)
  const setCmpTime = useCallback(
    (t: number) => {
      cmpClock.set(t)
      setCmpPanelTime(t)
    },
    [cmpClock],
  )
  const [progress, setProgress] = useState<{ done: number; total: number } | null>(null)
  const job = useRef<CompareJob | null>(null)
  const [cmpPlaying, setCmpPlaying] = useState(false)
  const [bench, setBench] = useState<BenchmarkResult | null>(null)

  const scenario = scenarios.find((s) => s.id === scenarioId)
  const fail = (what: string) => (e: Error) => setError(`${what}: ${e.message}`)

  // 1) Python motoru, senaryolar
  useEffect(() => {
    engine.onCrash((e) => {
      setPlaying(false)
      setBootFailed(true)
      setError(`Python motoru durdu: ${e.message}`)
    })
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
      .catch((e: Error) => {
        setBusy(null)
        setBootFailed(true)
        fail('Python motoru başlatılamadı')(e)
      })
  }, [attempt])
  const retryBoot = () => {
    setError(null)
    setBootFailed(false)
    setReady(false)
    setScenarioId('')
    setSt(null)
    setNet(null)
    setBusy('Python motoru yükleniyor…')
    setAttempt((n) => n + 1)
  }

  // 2) Senaryo, tohum veya ayarlar değişince yeni oturum
  const cancelCompare = useCallback(() => {
    job.current?.cancel()
    job.current = null
    setProgress(null)
  }, [])
  const startSession = useCallback(
    (o: Opts) => {
      if (!scenario) return
      const mine = ++epoch.current
      const current = () => epoch.current === mine
      cancelCompare()
      setCompare(null)
      setPairTraces((o) => (Object.keys(o).length ? {} : o))
      setCmpPlaying(false)
      setCmpTime(0)
      setPlaying(false)
      setPick(null)
      setBusy('Simülasyon hazırlanıyor…')
      engine
        .sessionNew({ scenario: scenario.id, policy: o.policy, routing: o.routing, seed: o.seed, auto_calls: o.auto_calls, overrides: o.overrides })
        .then((s) => {
          if (!current()) return
          setSt(s)
          setTime(0)
          setReport(null)
          setSelected(null)
          setNotice(null)
          setError(null)
        })
        .catch((e: Error) => current() && fail('Simülasyon kurulamadı')(e))
        .finally(() => current() && setBusy(null))
    },
    [scenario, cancelCompare, setCmpTime, setTime],
  )
  useEffect(() => {
    if (!ready || !scenario) return
    setNet(null)
    setSt(null)
    setBench(null)
    startSession(opts)
    const mine = epoch.current
    engine.network(scenario.id).then(
      (n) => epoch.current === mine && setNet(n),
      (e: Error) => epoch.current === mine && fail('Ağ yüklenemedi')(e),
    )
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [ready, scenario])

  const pb = useMemo(() => (net && st ? new Playback(st.trace, net) : null), [net, st])
  const end = st ? Math.max(st.duration_s, st.now) : 0

  // 3) Oynatma: ekran saati akar, motor ~5 kez/sn o saate getirilir.
  const syncing = useRef(false)
  const stNow = useRef(0)
  stNow.current = st?.now ?? 0
  useEffect(() => {
    if (!playing) return
    let raf = 0
    let last = performance.now()
    let panel = last
    const tick = (now: number) => {
      const t = clock.t + ((now - last) / 1000) * speed
      last = now
      if (now - panel >= PANEL_MS) {
        panel = now
        setTime(t)
      } else clock.set(t)
      raf = requestAnimationFrame(tick)
    }
    raf = requestAnimationFrame(tick)
    const iv = setInterval(() => {
      // Geçmiş izlenirken motorun ilerlemesi gerekmez; kayıt zaten elde.
      if (syncing.current || clock.t <= stNow.current) return
      syncing.current = true
      const mine = epoch.current
      engine
        .advanceTo(clock.t)
        .then((s) => {
          if (epoch.current !== mine) return
          setSt(s)
          const done = clock.t >= s.end || (clock.t >= s.duration_s && s.stats.active_calls === 0)
          if (done) setPlaying(false)
        })
        .catch((e: Error) => {
          if (epoch.current !== mine) return
          setPlaying(false) // hata varken saat akmaya devam etmesin
          fail('Simülasyon ilerletilemedi')(e)
        })
        .finally(() => (syncing.current = false))
    }, 200)
    return () => {
      cancelAnimationFrame(raf)
      clearInterval(iv)
      setTime(clock.t)
    }
  }, [playing, speed, clock, setTime])

  const past = !!st && !playing && time < st.now - 0.5

  // Komutlar: önce motoru ekrandaki saate getir (ileri ya da geri), sonra işlemi yap.
  const run = async (fn: () => Promise<SessionState>, { keepTime = false, sync = true } = {}): Promise<SessionState | null> => {
    setPlaying(false)
    const mine = epoch.current
    const slow = window.setTimeout(() => setBusy('Hesaplanıyor…'), 400)
    try {
      const t = clock.t
      if (sync && st && t > st.now) await engine.advanceTo(t)
      else if (sync && st && t < st.now - 0.5) {
        const back = await engine.rewindTo(t)
        if (epoch.current !== mine) return null
        setSt(back)
        setReport(null)
        setSelected(null)
      }
      const s = await fn()
      if (epoch.current !== mine) return null
      setSt(s)
      if (!keepTime) setTime(s.now)
      setError(null)
      return s
    } catch (e) {
      if (epoch.current === mine) setError((e as Error).message)
      return null
    } finally {
      window.clearTimeout(slow)
      if (epoch.current === mine) setBusy(null)
    }
  }
  const reset = () => {
    run(() => engine.reset(), { sync: false }).then((s) => {
      if (!s) return
      setReport(null)
      setSelected(null)
      setNotice(null)
      setPick(null)
    })
  }
  // Harita dışına düşen çağrı yalnızca günlüğe değil, görünür bir uyarıya da yazılır.
  const addCall = (lat: number, lon: number, prio: number, type?: string) => {
    setPick(null)
    setNotice(null)
    run(() => engine.addCall(lat, lon, prio, type)).then((s) => {
      const n = s?.notes[s.notes.length - 1]
      if (n?.text.includes('haritanın dışında')) setNotice(n.text[0].toLocaleUpperCase('tr') + n.text.slice(1))
    })
  }
  const closeRoad = (lat: number, lon: number, minutes: number | null) => {
    setPick(null)
    run(() => engine.closeRoad(lat, lon, minutes))
  }
  const makeReport = async () => {
    if (!scenario) return
    const mine = epoch.current
    try {
      if (st && clock.t > st.now) await run(() => engine.advanceTo(clock.t), { keepTime: true })
      const rep = await engine.report()
      if (epoch.current !== mine) return
      setReport({ ...rep, at: stNow.current })
      if (!bench) {
        // v1'deki gibi: rapor, algoritma performans testini de içerir.
        const b = await engine.benchmark(scenario.id, 50)
        if (epoch.current === mine) setBench(b)
      }
    } catch (e) {
      if (epoch.current === mine) fail('Rapor oluşturulamadı')(e as Error)
    }
  }
  // Kaydırıcı sürüklenirken her ara değer için değil, durunca hesapla.
  const seekTimer = useRef(0)
  const seek = (t: number) => {
    setPlaying(false)
    setTime(t)
    window.clearTimeout(seekTimer.current)
    seekTimer.current = window.setTimeout(() => {
      if (clock.t > stNow.current) run(() => engine.advanceTo(clock.t), { keepTime: true })
    }, 120)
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

  // 4) Karşılaştırma: önceden hesaplanmış istatistik (yoksa tarayıcıda, ayrı işçilerde) + iki kayıt
  const loadCompare = useCallback(
    async (computeSeeds?: number) => {
      if (!scenario) return
      cancelCompare()
      const mine = epoch.current
      const current = () => epoch.current === mine
      const custom = Object.keys(opts.overrides).length > 0
      const placeholder: CompareJob = { result: new Promise(() => {}), cancel: () => {} }
      job.current = placeholder
      try {
        if (!computeSeeds && !custom) {
          const r = await fetch(`${STATIC}/${scenario.id}/compare.json`).catch(() => null)
          const ready: CompareResult | null = r?.ok ? await r.json().catch(() => null) : null
          if (!current() || job.current !== placeholder) return
          if (ready) {
            job.current = null
            setCompare(ready)
            return
          }
        }
        const total = computeSeeds ?? 10
        setProgress({ done: 0, total })
        const started = engine.compareJob(
          scenario.id,
          policies.map((p) => p.id),
          total,
          opts.overrides,
          (done) => job.current === started && setProgress({ done, total }),
        )
        job.current = started
        const res = await started.result
        if (!current() || job.current !== started) return
        setCompare(res)
      } catch (e) {
        if (e instanceof Cancelled || !current()) return
        setError(`Karşılaştırma yüklenemedi: ${(e as Error).message}`)
      }
      job.current = null
      setProgress(null)
    },
    [scenario, policies, opts.overrides, cancelCompare],
  )
  const autoLoaded = useRef(-1)
  useEffect(() => {
    if (tab !== 'compare' || !scenario || !ready) return
    const mine = epoch.current
    if (!compare && autoLoaded.current !== mine) {
      autoLoaded.current = mine // iptal edilen hesap kendiliğinden yeniden başlamaz
      loadCompare()
    }
    const missing = [...new Set(pair)].filter((p) => !pairTraces[p])
    if (missing.length)
      Promise.all(missing.map((p) => engine.simulate(scenario.id, p, opts.seed, opts.overrides)))
        .then((list) => epoch.current === mine && setPairTraces((o) => ({ ...o, ...Object.fromEntries(list.map((t) => [t.meta.policy, t])) })))
        .catch((e: Error) => epoch.current === mine && fail('Karşılaştırma simülasyonu çalışmadı')(e))
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [tab, scenario, ready, pair, pairTraces, compare, opts])
  const pbA = useMemo(() => (net && pairTraces[pair[0]] ? new Playback(pairTraces[pair[0]], net) : null), [net, pairTraces, pair])
  const pbB = useMemo(() => (net && pairTraces[pair[1]] ? new Playback(pairTraces[pair[1]], net) : null), [net, pairTraces, pair])
  const cmpEnd = Math.max(pbA?.end ?? 0, pbB?.end ?? 0)
  useEffect(() => {
    if (!cmpPlaying) return
    let raf = 0
    let last = performance.now()
    let panel = last
    const tick = (now: number) => {
      const t = Math.min(cmpEnd, cmpClock.t + ((now - last) / 1000) * speed)
      last = now
      if (now - panel >= PANEL_MS || t >= cmpEnd) {
        panel = now
        setCmpTime(t)
      } else cmpClock.set(t)
      if (t >= cmpEnd) setCmpPlaying(false)
      else raf = requestAnimationFrame(tick)
    }
    raf = requestAnimationFrame(tick)
    return () => {
      cancelAnimationFrame(raf)
      setCmpTime(cmpClock.t)
    }
  }, [cmpPlaying, speed, cmpEnd, cmpClock, setCmpTime])

  const runBench = (pairs: number) => {
    if (!scenario) return
    setBusy(`${pairs} rastgele rota üç algoritmayla hesaplanıyor…`)
    setError(null)
    const mine = epoch.current
    engine
      .benchmark(scenario.id, pairs)
      .then((b) => epoch.current === mine && setBench(b))
      .catch((e: Error) => epoch.current === mine && fail('Performans testi çalışmadı')(e))
      .finally(() => epoch.current === mine && setBusy(null))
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
                  {net && <MapView net={net} playback={p} clock={cmpClock} basemap={basemap} dark={dark} compact />}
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
                  clock={clock}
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
                  onCreate={(prio, type) => addCall(pick[1], pick[0], prio, type)}
                  onCloseRoad={(minutes) => closeRoad(pick[1], pick[0], minutes)}
                />
              )}
            </div>
            <Player
              time={time}
              end={end}
              playing={playing}
              speed={speed}
              onToggle={() => setPlaying((x) => !x)}
              onSeek={seek}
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
              <button className="ctl" onClick={reset} title="Simülasyonu sıfırla">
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
            {bootFailed ? (
              <button className="link" onClick={retryBoot}>
                Yeniden dene
              </button>
            ) : (
              <button className="link" onClick={() => setError(null)}>
                Kapat
              </button>
            )}
          </div>
        )}
        {notice && tab === 'sim' && (
          <div className="notice" role="status">
            {notice}
            <button className="link" onClick={() => setNotice(null)}>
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
            onAddCall={addCall}
            onTestPoints={() => run(() => engine.addTestPoints())}
            onPolicy={(p) => run(() => engine.setPolicy(p), { keepTime: true })}
            onRouting={(r) => run(() => engine.setRouting(r), { keepTime: true })}
            onCloseRoad={closeRoad}
            onReopenRoad={(u, v) => run(() => engine.reopenRoad(u, v))}
            onReport={makeReport}
            bench={bench}
            past={past}
            onLive={() => setTime(st.now)}
            report={report}
            selected={selected}
            onSelect={setSelected}
          />
        )}
        {tab === 'compare' && progress && (
          <div className="progress" role="status">
            <div>
              <span>
                {policies.length} politika hesaplanıyor: {progress.done}/{progress.total} tohum
              </span>
              <button className="link" onClick={cancelCompare}>
                İptal
              </button>
            </div>
            <progress max={progress.total} value={progress.done} />
            <span className="muted">Bu sırada uygulamayı kullanabilirsiniz.</span>
          </div>
        )}
        {tab === 'compare' && !compare && !progress && ready && (
          <div className="panel-body">
            <button className="secondary" onClick={() => loadCompare()}>
              Karşılaştırmayı hesapla
            </button>
          </div>
        )}
        {tab === 'compare' && compare && (
          <>
            <ComparePanel result={compare} />
            <div className="panel-body">
              <button className="secondary" disabled={!!progress} onClick={() => loadCompare(30)}>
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
              // Politika ve rota Simülasyon sekmesinden değiştirilmiş olabilir: son seçim korunur.
              const next = { ...o, ...(st && { policy: st.options.policy, routing: st.options.routing }), overrides: normalize(o.overrides, scenario) }
              setOpts(next)
              startSession(next)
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
              {typeLabel(t)}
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
  const hours = ov.duration_h ?? scenario.duration_h
  const problem = !Number.isInteger(draft.seed)
    ? 'Tohum bir tam sayı olmalı.'
    : !(hours >= 1 && hours <= 24)
      ? 'Süre 1 ile 24 saat arasında olmalı.'
      : stations.some((x) => Object.values(x.vehicles).some((n) => !Number.isInteger(n) || n < 0 || n > 20))
        ? 'Araç sayıları 0 ile 20 arasında tam sayı olmalı.'
        : null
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
          <input type="number" step={1} value={numText(draft.seed)} onChange={(e) => setDraft({ ...draft, seed: numValue(e.target.value) })} />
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
          <input type="number" min={1} max={24} value={numText(ov.duration_h ?? scenario.duration_h)} onChange={(e) => setOv({ duration_h: numValue(e.target.value) })} />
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
                        value={numText(stations[i].vehicles[k] ?? 0)}
                        onChange={(e) => {
                          const next = stations.map((x, j) => (j === i ? { vehicles: { ...x.vehicles, [k]: numValue(e.target.value) } } : x))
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
        <button className="primary" disabled={!dirty || !!problem} onClick={() => onApply(draft)}>
          Uygula ve yeniden başlat
        </button>
        <button className="link" onClick={() => onApply({ ...draft, overrides: {}, seed: scenario.seed, auto_calls: true })}>
          Varsayılana dön
        </button>
        {problem && <span className="field-error">{problem}</span>}
      </div>
    </div>
  )
}
