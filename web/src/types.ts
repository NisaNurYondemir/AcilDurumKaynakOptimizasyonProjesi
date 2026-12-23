// Python tarafındaki acil_dispatch/sim/trace.py çıktısının tipleri.

export type VehicleKind = 'ambulance' | 'fire' | 'police'
export type VehicleStateCode =
  | 'IDLE'
  | 'DISPATCHED'
  | 'ON_SCENE'
  | 'RETURNING'
  | 'TRANSPORTING'
  | 'AT_HOSPITAL'
  | 'PATROLLING'
export type EventKind =
  | 'CALL'
  | 'ASSIGN'
  | 'REROUTE'
  | 'ARRIVE'
  | 'CLEAR'
  | 'HOME'
  | 'ESCALATE'
  | 'PARTIAL'
  | 'RECALL'
  | 'TRANSPORT'
  | 'HOSPITAL'
  | 'HANDOVER'
  | 'CLOSE'
  | 'REOPEN'
  | 'DETOUR'
export type TripPurpose = 'scene' | 'hospital' | 'return' | 'patrol'

export interface Network {
  nodes: [number, number][] // [boylam, enlem]
  node_ids: number[]
  edges: [number, number, 0 | 1, [number, number][] | null][] // [u, v, ana cadde mi, kıvrımlar (u→v)]
}

export interface IncidentRec {
  id: number
  type: string
  node: number
  priority: 1 | 2 | 3 | 4
  created: number
  first_dispatch: number | null
  resolved: number | null
  service: number
  requirements: Record<string, number>
  assigned: Record<string, number[]>
  req_log?: [number, Record<string, number>][] // gereksinimin geçmişi (büyüme, eksik ekip)
  arrivals: Record<string, number>
  transport?: boolean
  hospital?: number | null
  hospital_arrival?: number | null
  escalated?: number | null
}

export interface HospitalRec {
  id: number
  name: string
  node: number
  capacity: number
  specialties: string[]
  source?: string
}

export interface Metrics {
  policy: string
  seed: number
  calls: number
  resolved: number
  unserved: number
  first_resp_mean_min: number | null
  first_resp_p90_min: number | null
  full_resp_mean_min: number | null
  full_resp_p90_min: number | null
  within_target_pct: number | null
  critical_within_target_pct: number | null
  queue_wait_mean_min: number | null
  utilization_pct: number | null
  reroutes: number
  decision_ms_mean: number | null
  shortest_path_searches: number
  transports?: number
  call_to_hospital_mean_min?: number | null
  hospital_wait_mean_min?: number | null
  escalations?: number
  patrol_dispatches?: number
  partial_starts?: number
  closure_reroutes?: number
  partial_pct?: number | null
  pending?: number // çözülmemişler içinde hâlâ araç bekleyenler
}

export interface Trace {
  version: number
  meta: {
    scenario: string
    policy: string
    policy_description: string
    seed: number
    duration_s: number
    end_s: number
    target_response_min: number
    synthetic_network: boolean
  }
  stations: { name: string; node: number; vehicles: Record<string, number>; source?: string }[]
  vehicles: { id: number; kind: VehicleKind; home: number }[]
  incidents: IncidentRec[]
  // [araç, olay, düğümler, zamanlar, rota algoritması, hesap ms, genişletilen düğüm, uzunluk m, amaç]
  trips: [number, number | null, number[], number[], string | null, number | null, number | null, number | null, TripPurpose?][]
  hospitals?: HospitalRec[]
  patrol_vehicles?: number[]
  // Yol kapatmaları: [u, v (düğüm indeksi), başlangıç, bitiş veya null, yol adı]
  closures?: [number, number, number, number | null, string][]
  // Saatlik [ana cadde, ara sokak] hız çarpanları; trafik yoksa null
  traffic?: [number, number][] | null
  states: [number, number, VehicleStateCode][]
  events: [number, EventKind, number | null, number | null][]
  metrics: Metrics
}

export interface ScenarioInfo {
  id: string
  name: string
  description: string
  seed: number
  duration_h: number
  target_response_min: number
  network_kind: string
  traffic?: { preset: string; start_hour: number } | null
  available: boolean
  stations: { name: string; vehicles: Record<string, number>; source?: string }[]
  incident_types: { name: string; requirements: Record<string, number> }[]
  trace_seeds?: number[]
  compare_seeds?: number
}

export interface PolicyInfo {
  id: string
  description: string
}

export interface Overrides {
  arrival_scale?: number
  duration_h?: number
  stations?: { vehicles: Record<string, number> }[]
  // Trafik: başlangıç saati (0–23) veya null (trafik yok). Verilmezse senaryonun ayarı.
  traffic?: number | null
}

export interface CompareResult {
  scenario: string
  policies: string[]
  seeds: number
  first_seed: number
  fields: { id: string; label: string }[]
  summary: Record<string, Record<string, { mean: number | null; ci: number | null }>>
  tests: { base: string; other: string; field: string; mean_diff: number | null; p_value: number | null }[]
  runs: Metrics[]
}
