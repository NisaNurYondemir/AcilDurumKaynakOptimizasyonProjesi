import type { Trace, VehicleKind, VehicleStateCode } from '../types'

export interface SessionState {
  now: number
  next_event: number | null
  // O anki trafik: saat ve hız çarpanları (1 = serbest akış). Trafik yoksa null.
  traffic_now?: { hour: number; arterial: number; local: number } | null
  end: number
  duration_s: number
  options: { policy: string; routing: string; seed: number; auto_calls: boolean }
  trace: Trace
  queue: { id: number; type: string; priority: 1 | 2 | 3 | 4; created: number; missing: Record<string, number> }[]
  fleet: {
    id: number
    kind: VehicleKind
    state: VehicleStateCode
    incident: number | null
    algorithm: string | null
    route_ms: number | null
    route_m: number | null
  }[]
  stats: {
    time: number
    total_calls: number
    resolved_calls: number
    active_calls: number
    idle_vehicles: number
    vehicles: number
    pending_calls: number
  }
  notes: { t: number; text: string; incident?: number; snapped_m?: number }[]
}

export interface Summ {
  mean: number | null
  ci: number | null
}

export interface BenchmarkResult {
  pairs: number
  seed: number
  nodes: number
  edges: number
  algorithms: Record<
    string,
    {
      ms: Summ
      dist_m: Summ
      mem_kb: Summ
      expanded: Summ
      ratio: Summ
      ratio_max: number | null
      success_pct: number
      samples: Record<string, (number | null)[]>
    }
  >
}
