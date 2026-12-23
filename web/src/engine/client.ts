// Python motoruna (Web Worker + Pyodide) istemci. Tüm çağrılar sırayla işlenir.
import type { CompareResult, Network, Overrides, PolicyInfo, ScenarioInfo, Trace } from '../types'
import type { BenchmarkResult, SessionState } from './types'

let worker: Worker | null = null
let seq = 0
const pending = new Map<number, { resolve: (v: unknown) => void; reject: (e: Error) => void }>()

function getWorker(): Worker {
  if (!worker) {
    worker = new Worker(new URL('./worker.ts', import.meta.url), { type: 'module' })
    worker.onmessage = (e: MessageEvent) => {
      const { id, ok, result, error } = e.data
      const p = pending.get(id)
      if (!p) return
      pending.delete(id)
      if (ok) p.resolve(result)
      else p.reject(new Error(error))
    }
  }
  return worker
}

function send<T>(method: string, args?: unknown): Promise<T> {
  const id = ++seq
  const root = new URL(import.meta.env.BASE_URL, window.location.href).href
  return new Promise<T>((resolve, reject) => {
    pending.set(id, { resolve: resolve as (v: unknown) => void, reject })
    getWorker().postMessage({ id, method, args, root })
  })
}

export const engine = {
  init: () => send<null>('__init'),
  scenarios: () => send<ScenarioInfo[]>('scenarios'),
  policies: () => send<PolicyInfo[]>('policies'),
  network: (scenario: string) => send<Network>('network', { scenario }),
  simulate: (scenario: string, policy: string, seed: number, overrides?: Overrides) =>
    send<Trace>('simulate', { scenario, policy, seed, overrides }),
  compare: (scenario: string, policies: string[], seeds: number, overrides?: Overrides) =>
    send<CompareResult>('compare', { scenario, policies, seeds, overrides }),
  benchmark: (scenario: string, pairs: number, seed = 0) => send<BenchmarkResult>('benchmark', { scenario, pairs, seed }),

  sessionNew: (a: { scenario: string; policy: string; routing: string; seed: number; auto_calls: boolean; overrides?: Overrides }) =>
    send<SessionState>('session_new', a),
  state: () => send<SessionState>('state'),
  step: () => send<SessionState>('step'),
  advanceTo: (t: number) => send<SessionState>('advance_to', { t }),
  advanceBy: (seconds: number) => send<SessionState>('advance_by', { seconds }),
  addCall: (lat: number, lon: number, priority: number, type_name?: string) =>
    send<SessionState>('add_call', { lat, lon, priority, type_name }),
  closeRoad: (lat: number, lon: number, minutes: number | null) => send<SessionState>('close_road', { lat, lon, minutes }),
  reopenRoad: (u: number, v: number) => send<SessionState>('reopen_road', { u, v }),
  addTestPoints: () => send<SessionState>('add_test_points'),
  setPolicy: (policy: string) => send<SessionState>('set_policy', { policy }),
  setRouting: (routing: string) => send<SessionState>('set_routing', { routing }),
  reset: () => send<SessionState>('reset'),
  report: () => send<SessionReport>('report'),
}

export interface SessionReport {
  metrics: Trace['metrics']
  routing: Record<string, { trips: number; compute_ms: number; length_m: number }>
}
