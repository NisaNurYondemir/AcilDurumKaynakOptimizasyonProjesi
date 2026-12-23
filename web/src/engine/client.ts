// Python motoruna (Web Worker + Pyodide) istemci. Bir işçiye giden çağrılar sırayla işlenir.
import type { CompareResult, Metrics, Network, Overrides, PolicyInfo, ScenarioInfo, Trace } from '../types'
import type { BenchmarkResult, SessionState } from './types'

type Pending = { resolve: (v: unknown) => void; reject: (e: Error) => void }

class EngineWorker {
  private worker: Worker | null = null
  private seq = 0
  private pending = new Map<number, Pending>()
  onCrash: ((e: Error) => void) | null = null

  private get(): Worker {
    if (!this.worker) {
      const w = new Worker(new URL('./worker.ts', import.meta.url), { type: 'module' })
      w.onmessage = (e: MessageEvent) => {
        const { id, ok, result, error } = e.data
        const p = this.pending.get(id)
        if (!p) return
        this.pending.delete(id)
        if (ok) p.resolve(result)
        else p.reject(new Error(error))
      }
      w.onerror = (e) => {
        const err = new Error(e.message || 'Python motoru beklenmedik biçimde durdu')
        this.stop(err)
        this.onCrash?.(err)
      }
      this.worker = w
    }
    return this.worker
  }

  send<T>(method: string, args?: unknown): Promise<T> {
    const id = ++this.seq
    const root = new URL(import.meta.env.BASE_URL, window.location.href).href
    return new Promise<T>((resolve, reject) => {
      this.pending.set(id, { resolve: resolve as (v: unknown) => void, reject })
      this.get().postMessage({ id, method, args, root })
    })
  }

  /** İşçiyi kapatır; bekleyen çağrılar ``reason`` ile reddedilir. */
  stop(reason: Error) {
    this.worker?.terminate()
    this.worker = null
    const waiting = [...this.pending.values()]
    this.pending.clear()
    for (const p of waiting) p.reject(reason)
  }

  /** Motoru başlatır. Başarısız olursa işçi kapatılır ki yeniden denenebilsin. */
  async init(): Promise<void> {
    try {
      await this.send<null>('__init')
    } catch (e) {
      this.stop(e as Error)
      throw e
    }
  }
}

const main = new EngineWorker()
const send = <T>(method: string, args?: unknown) => main.send<T>(method, args)

export class Cancelled extends Error {}

export interface CompareJob {
  result: Promise<CompareResult>
  cancel: () => void
}

/** Karşılaştırmayı ayrı işçilerde hesaplar: simülasyon bu sırada kullanılabilir,
 *  ilerleme tohum tohum bildirilir ve hesap istenince iptal edilir. */
function compareJob(
  scenario: string,
  policies: string[],
  seeds: number,
  overrides: Overrides,
  onProgress: (done: number) => void,
): CompareJob {
  const memory = (navigator as { deviceMemory?: number }).deviceMemory ?? 8
  const count = Math.min(seeds, (navigator.hardwareConcurrency ?? 2) >= 4 && memory >= 4 ? 2 : 1)
  const workers = Array.from({ length: count }, () => new EngineWorker())
  const stop = (e: Error) => workers.forEach((w) => w.stop(e))
  const work = async () => {
    const runs: Metrics[] = []
    let next = 0
    let done = 0
    await Promise.all(
      workers.map(async (w) => {
        await w.init()
        while (next < seeds) {
          const index = next++
          runs.push(...(await w.send<Metrics[]>('compare_runs', { scenario, policies, index, overrides })))
          onProgress(++done)
        }
      }),
    )
    return workers[0].send<CompareResult>('compare_summary', { scenario, policies, runs })
  }
  return {
    result: work().finally(() => stop(new Cancelled('Hesap bitti'))),
    cancel: () => stop(new Cancelled('Hesap iptal edildi')),
  }
}

export const engine = {
  init: () => main.init(),
  onCrash: (f: (e: Error) => void) => {
    main.onCrash = f
  },
  scenarios: () => send<ScenarioInfo[]>('scenarios'),
  policies: () => send<PolicyInfo[]>('policies'),
  network: (scenario: string) => send<Network>('network', { scenario }),
  simulate: (scenario: string, policy: string, seed: number, overrides?: Overrides) =>
    send<Trace>('simulate', { scenario, policy, seed, overrides }),
  compareJob,
  benchmark: (scenario: string, pairs: number, seed = 0) => send<BenchmarkResult>('benchmark', { scenario, pairs, seed }),

  sessionNew: (a: { scenario: string; policy: string; routing: string; seed: number; auto_calls: boolean; overrides?: Overrides }) =>
    send<SessionState>('session_new', a),
  step: () => send<SessionState>('step'),
  advanceTo: (t: number) => send<SessionState>('advance_to', { t }),
  advanceBy: (seconds: number) => send<SessionState>('advance_by', { seconds }),
  /** Geçmişteki ana döner; o andan sonrası silinir. */
  rewindTo: (t: number) => send<SessionState>('rewind_to', { t }),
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
