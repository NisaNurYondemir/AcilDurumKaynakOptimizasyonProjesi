// Kaydı (trace) zamana göre sorgulamak için ön işlenmiş yapı.
import type { EventKind, IncidentRec, Network, Trace, TripPurpose, VehicleKind, VehicleStateCode } from './types'

// Kayıttaki zamanlar 0,1 sn'ye yuvarlıdır; "şu an" olan olay sorguda kaçmasın.
const EPS = 0.051

interface Trip {
  algorithm: string | null
  incident: number | null
  path: number[]
  times: number[]
  length: number | null
  purpose: TripPurpose | undefined
}

export type IncidentStatus = 'waiting' | 'enroute' | 'onscene'

export interface VehicleView {
  id: number
  kind: VehicleKind
  state: VehicleStateCode
  pos: [number, number]
  incident: number | null
  remaining: [number, number][] | null // yolda ise kalan rota
}

export interface IncidentView {
  rec: IncidentRec
  status: IncidentStatus
  arrived: number
  required: number
}

export interface QueueRow {
  id: number
  type: string
  priority: 1 | 2 | 3 | 4
  created: number
  missing: Record<string, number>
}

export interface FleetRow {
  id: number
  kind: VehicleKind
  state: VehicleStateCode
  incident: number | null
  algorithm: string | null
  length: number | null
}

type Geoms = Map<string, { pts: [number, number][]; cum: number[] }>
// Kenar kıvrımları ağa bağlıdır, kayda değil: her yeni kayıtta yeniden hesaplanmaz.
const geomCache = new WeakMap<Network, Geoms>()

function geometries(net: Network): Geoms {
  let geoms = geomCache.get(net)
  if (!geoms) {
    geoms = new Map()
    for (const [u, v, , geom] of net.edges) {
      if (!geom || geom.length < 3) continue
      geoms.set(`${u}-${v}`, withCum(geom))
      geoms.set(`${v}-${u}`, withCum([...geom].reverse()))
    }
    geomCache.set(net, geoms)
  }
  return geoms
}

/** times dizisinde times[i] <= t olan en büyük i; yoksa -1. */
function lastLE(times: number[], t: number): number {
  let lo = 0
  let hi = times.length - 1
  let ans = -1
  while (lo <= hi) {
    const mid = (lo + hi) >> 1
    if (times[mid] <= t) {
      ans = mid
      lo = mid + 1
    } else hi = mid - 1
  }
  return ans
}

export class Playback {
  readonly trace: Trace
  readonly net: Network
  private trips = new Map<number, Trip[]>()
  private tripStarts = new Map<number, number[]>()
  private states = new Map<number, { t: number[]; s: VehicleStateCode[] }>()
  readonly eventTimes: number[]
  // Kenar kıvrımları: "u-v" → u'dan v'ye [boylam, enlem] noktaları ve birikimli uzunluk oranları
  private geoms: Geoms
  // Olay → [zaman, araç tipi, +1 atandı / −1 geri çağrıldı]
  private assignments = new Map<number, [number, VehicleKind, 1 | -1][]>()

  constructor(trace: Trace, net: Network) {
    this.trace = trace
    this.net = net
    this.geoms = geometries(net)
    const kindOf = new Map(trace.vehicles.map((v) => [v.id, v.kind]))
    for (const [t, k, vid, iid] of trace.events) {
      if (vid == null || iid == null || (k !== 'ASSIGN' && k !== 'REROUTE' && k !== 'RECALL')) continue
      if (!this.assignments.has(iid)) this.assignments.set(iid, [])
      this.assignments.get(iid)!.push([t, kindOf.get(vid)!, k === 'RECALL' ? -1 : 1])
    }
    for (const v of trace.vehicles) {
      this.trips.set(v.id, [])
      this.states.set(v.id, { t: [], s: [] })
    }
    for (const [vid, iid, path, times, algorithm, , , length, purpose] of trace.trips)
      this.trips.get(vid)!.push({ incident: iid, path, times, algorithm, length, purpose })
    for (const [vid, list] of this.trips) {
      list.sort((a, b) => a.times[0] - b.times[0])
      this.tripStarts.set(vid, list.map((tr) => tr.times[0]))
    }
    for (const [t, vid, s] of trace.states) {
      const st = this.states.get(vid)!
      st.t.push(t)
      st.s.push(s)
    }
    this.eventTimes = trace.events.map((e) => e[0])
  }

  /** u→v kenarı üzerinde f (0..1) oranındaki nokta; kıvrım varsa sokağı izler. */
  private along(u: number, v: number, f: number): [number, number] {
    const g = this.geoms.get(`${u}-${v}`)
    if (!g) {
      const a = this.coord(u)
      const b = this.coord(v)
      return [a[0] + (b[0] - a[0]) * f, a[1] + (b[1] - a[1]) * f]
    }
    const { pts, cum } = g
    let i = 1
    while (i < cum.length - 1 && cum[i] < f) i++
    const span = cum[i] - cum[i - 1]
    const k = span > 0 ? (f - cum[i - 1]) / span : 1
    const a = pts[i - 1]
    const b = pts[i]
    return [a[0] + (b[0] - a[0]) * k, a[1] + (b[1] - a[1]) * k]
  }

  /** Kalan rota çizgisi: aracın konumundan, kenar kıvrımlarıyla. */
  private routeFrom(pos: [number, number], path: number[], from: number, partialEdge: [number, number, number] | null): [number, number][] {
    const out: [number, number][] = [pos]
    if (partialEdge) {
      const [u, v, f] = partialEdge
      const g = this.geoms.get(`${u}-${v}`)
      if (g) g.pts.forEach((p, j) => g.cum[j] > f && j < g.pts.length - 1 && out.push(p))
    }
    for (let j = from; j < path.length; j++) {
      if (j > from) {
        const g = this.geoms.get(`${path[j - 1]}-${path[j]}`)
        if (g) for (let q = 1; q < g.pts.length - 1; q++) out.push(g.pts[q])
      }
      out.push(this.coord(path[j]))
    }
    return out
  }

  get end(): number {
    return Math.max(this.trace.meta.end_s ?? 0, this.trace.meta.duration_s)
  }

  coord(node: number): [number, number] {
    return this.net.nodes[node]
  }

  vehicleAt(vid: number, kind: VehicleKind, home: number, t: number): VehicleView {
    const state = this.stateAt(vid, t)
    const list = this.trips.get(vid)!
    const ti = lastLE(this.tripStarts.get(vid)!, t)
    if (ti < 0) return { id: vid, kind, state, pos: this.coord(home), incident: this.tripFor(vid, state, t)?.incident ?? null, remaining: null }
    const trip = list[ti]
    const { path, times } = trip
    const last = times.length - 1
    let pos: [number, number]
    let k: number
    let partial: [number, number, number] | null = null
    if (t >= times[last]) {
      pos = this.coord(path[last])
      k = last
    } else {
      const i = Math.max(0, lastLE(times, t))
      const span = times[i + 1] - times[i]
      const f = span > 0 ? (t - times[i]) / span : 1
      pos = this.along(path[i], path[i + 1], f)
      partial = [path[i], path[i + 1], f]
      k = i + 1
    }
    const moving = t < times[last]
    const showRoute = state === 'DISPATCHED' || state === 'TRANSPORTING'
    const remaining = moving && showRoute ? this.routeFrom(pos, path, k, partial) : null
    const onTask = state === 'DISPATCHED' || state === 'ON_SCENE' || state === 'TRANSPORTING' || state === 'AT_HOSPITAL'
    return { id: vid, kind, state, pos, incident: onTask ? (this.tripFor(vid, state, t)?.incident ?? null) : null, remaining }
  }

  private stateAt(vid: number, t: number): VehicleStateCode {
    const st = this.states.get(vid)!
    const i = lastLE(st.t, t + EPS)
    return i >= 0 ? st.s[i] : 'IDLE'
  }

  /** Aracın o anki görevine ait yolculuk. Atanmış ama henüz yola çıkmamış araçta
   *  (çıkış hazırlığı ya da kenarın sonunu bekleme) sıradaki yolculuktur. */
  private tripFor(vid: number, state: VehicleStateCode, t: number): Trip | null {
    const list = this.trips.get(vid)!
    const i = lastLE(this.tripStarts.get(vid)!, t + EPS)
    if (state === 'DISPATCHED' && (i < 0 || list[i].purpose !== 'scene') && list[i + 1]?.purpose === 'scene') return list[i + 1]
    return i >= 0 ? list[i] : null
  }

  /** Aracın t anında izlediği (ya da en son izlediği) rotanın algoritması. */
  tripAlgorithm(vid: number, t: number): string | null {
    return this.tripFor(vid, this.stateAt(vid, t), t)?.algorithm ?? null
  }

  /** Araç tablosu: t anındaki durum. */
  fleet(t: number): FleetRow[] {
    return this.trace.vehicles.map((v) => {
      const state = this.stateAt(v.id, t)
      const trip = this.tripFor(v.id, state, t)
      const onTask = state === 'DISPATCHED' || state === 'ON_SCENE' || state === 'TRANSPORTING' || state === 'AT_HOSPITAL'
      return { id: v.id, kind: v.kind, state, incident: onTask ? (trip?.incident ?? null) : null, algorithm: trip?.algorithm ?? null, length: trip?.length ?? null }
    })
  }

  /** Olayın t anındaki gereksinimi (sonradan büyümüş ya da eksik ekiple başlamış olabilir). */
  requirementsAt(rec: IncidentRec, t: number): Record<string, number> {
    const log = rec.req_log
    if (!log?.length) return rec.requirements
    const i = lastLE(log.map((r) => r[0]), t + EPS)
    return log[Math.max(0, i)][1]
  }

  /** t anında araç bekleyen çağrılar: önce öncelik, sonra geliş sırası. */
  queue(t: number): QueueRow[] {
    const out: QueueRow[] = []
    for (const rec of this.trace.incidents) {
      if (rec.created > t + EPS || (rec.resolved !== null && rec.resolved <= t + EPS)) continue
      const missing: Record<string, number> = { ...this.requirementsAt(rec, t) }
      for (const [at, kind, d] of this.assignments.get(rec.id) ?? []) if (at <= t + EPS) missing[kind] = (missing[kind] ?? 0) - d
      for (const k of Object.keys(missing)) if (missing[k] <= 0) delete missing[k]
      if (Object.keys(missing).length) out.push({ id: rec.id, type: rec.type, priority: rec.priority, created: rec.created, missing })
    }
    return out.sort((a, b) => b.priority - a.priority || a.created - b.created || a.id - b.id)
  }

  vehicles(t: number): VehicleView[] {
    return this.trace.vehicles.map((v) => this.vehicleAt(v.id, v.kind, v.home, t))
  }

  incidents(t: number): IncidentView[] {
    t += EPS
    const out: IncidentView[] = []
    for (const rec of this.trace.incidents) {
      if (rec.created > t) continue
      if (rec.resolved !== null && rec.resolved <= t) continue
      const required = Object.values(this.requirementsAt(rec, t)).reduce((a, b) => a + b, 0)
      const arrived = Object.values(rec.arrivals).filter((x) => x <= t).length
      let status: IncidentStatus = 'waiting'
      if (arrived >= required) status = 'onscene'
      else if (rec.first_dispatch !== null && rec.first_dispatch <= t) status = 'enroute'
      out.push({ rec, status, arrived, required })
    }
    return out
  }

  /** t anına kadar olan son n günlük kaydı, yeniden eskiye. */
  recentEvents(t: number, n = 40): [number, EventKind, number | null, number | null][] {
    const i = lastLE(this.eventTimes, t + EPS)
    const out = []
    for (let j = i; j >= 0 && out.length < n; j--) out.push(this.trace.events[j])
    return out
  }

  /** t anına kadarki sayaçlar. */
  counters(t: number) {
    t += EPS
    let calls = 0
    let resolved = 0
    let withinTarget = 0
    let responded = 0
    const target = this.trace.meta.target_response_min * 60
    for (const r of this.trace.incidents) {
      if (r.created > t) continue
      calls++
      if (r.resolved !== null && r.resolved <= t) resolved++
      const firsts = Object.values(r.arrivals).filter((x) => x <= t)
      if (firsts.length) {
        responded++
        if (Math.min(...firsts) - r.created <= target) withinTarget++
      }
    }
    return { calls, resolved, responded, withinTarget }
  }
}

export function fmtClock(t: number): string {
  const s = Math.max(0, Math.floor(t))
  const h = Math.floor(s / 3600)
  const m = Math.floor((s % 3600) / 60)
  const sec = s % 60
  return `${String(h).padStart(2, '0')}:${String(m).padStart(2, '0')}:${String(sec).padStart(2, '0')}`
}

function withCum(pts: [number, number][]) {
  const d = [0]
  for (let i = 1; i < pts.length; i++) {
    const dx = (pts[i][0] - pts[i - 1][0]) * Math.cos((pts[i][1] * Math.PI) / 180)
    const dy = pts[i][1] - pts[i - 1][1]
    d.push(d[i - 1] + Math.hypot(dx, dy))
  }
  const total = d[d.length - 1] || 1
  return { pts, cum: d.map((x) => x / total) }
}
