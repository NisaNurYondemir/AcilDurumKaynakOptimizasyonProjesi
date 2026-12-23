// Kaydı (trace) zamana göre sorgulamak için ön işlenmiş yapı.
import type { EventKind, IncidentRec, Network, Trace, VehicleKind, VehicleStateCode } from './types'

interface Trip {
  algorithm: string | null
  incident: number | null
  path: number[]
  times: number[]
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
  private geoms = new Map<string, { pts: [number, number][]; cum: number[] }>()

  constructor(trace: Trace, net: Network) {
    this.trace = trace
    this.net = net
    for (const v of trace.vehicles) {
      this.trips.set(v.id, [])
      this.states.set(v.id, { t: [], s: [] })
    }
    for (const [vid, iid, path, times, algorithm] of trace.trips) this.trips.get(vid)!.push({ incident: iid, path, times, algorithm })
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
    for (const [u, v, , geom] of net.edges) {
      if (!geom || geom.length < 3) continue
      this.geoms.set(`${u}-${v}`, withCum(geom))
      this.geoms.set(`${v}-${u}`, withCum([...geom].reverse()))
    }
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
    const st = this.states.get(vid)!
    const si = lastLE(st.t, t)
    const state: VehicleStateCode = si >= 0 ? st.s[si] : 'IDLE'
    const list = this.trips.get(vid)!
    const ti = lastLE(this.tripStarts.get(vid)!, t)
    if (ti < 0) return { id: vid, kind, state, pos: this.coord(home), incident: null, remaining: null }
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
    return { id: vid, kind, state, pos, incident: onTask ? trip.incident : null, remaining }
  }

  /** Aracın t anında izlediği (ya da en son izlediği) rotanın algoritması. */
  tripAlgorithm(vid: number, t: number): string | null {
    const i = lastLE(this.tripStarts.get(vid) ?? [], t)
    return i >= 0 ? this.trips.get(vid)![i].algorithm : null
  }

  vehicles(t: number): VehicleView[] {
    return this.trace.vehicles.map((v) => this.vehicleAt(v.id, v.kind, v.home, t))
  }

  incidents(t: number): IncidentView[] {
    const out: IncidentView[] = []
    for (const rec of this.trace.incidents) {
      if (rec.created > t) continue
      if (rec.resolved !== null && rec.resolved <= t) continue
      const required = Object.values(rec.requirements).reduce((a, b) => a + b, 0)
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
    const i = lastLE(this.eventTimes, t)
    const out = []
    for (let j = i; j >= 0 && out.length < n; j--) out.push(this.trace.events[j])
    return out
  }

  /** t anına kadarki sayaçlar. */
  counters(t: number) {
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
