// Veri kaynağı: canlı API varsa onu, yoksa GitHub Pages'teki statik demo verisini kullanır.
import type { CompareResult, Network, Overrides, PolicyInfo, ScenarioInfo, Trace } from './types'

const API = (import.meta.env.VITE_API_URL as string | undefined)?.replace(/\/$/, '') ?? ''
const STATIC = `${import.meta.env.BASE_URL}data`

export type Mode = 'live' | 'static'

async function getJson<T>(url: string, init?: RequestInit): Promise<T> {
  const r = await fetch(url, init)
  if (!r.ok) {
    let msg = `${r.status} ${r.statusText}`
    try {
      const body = await r.json()
      if (body?.detail) msg = typeof body.detail === 'string' ? body.detail : JSON.stringify(body.detail)
    } catch {
      /* gövde JSON değil */
    }
    throw new Error(msg)
  }
  return r.json() as Promise<T>
}

const post = <T,>(path: string, body: unknown) =>
  getJson<T>(`${API}${path}`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
  })

export interface DataSource {
  mode: Mode
  scenarios(): Promise<ScenarioInfo[]>
  policies(): Promise<PolicyInfo[]>
  network(scenario: string): Promise<Network>
  trace(scenario: string, policy: string, seed: number, overrides?: Overrides): Promise<Trace>
  compare(scenario: string, policies: string[], seeds: number, overrides?: Overrides): Promise<CompareResult>
}

const liveSource: DataSource = {
  mode: 'live',
  scenarios: () => getJson(`${API}/api/scenarios`),
  policies: () => getJson(`${API}/api/policies`),
  network: (s) => getJson(`${API}/api/network/${encodeURIComponent(s)}`),
  trace: (scenario, policy, seed, overrides) => post('/api/simulate', { scenario, policy, seed, overrides }),
  compare: (scenario, policies, seeds, overrides) => post('/api/compare', { scenario, policies, seeds, overrides }),
}

function staticSource(): DataSource {
  let index: Promise<{ scenarios: ScenarioInfo[]; policies: PolicyInfo[] }> | null = null
  const idx = () => (index ??= getJson(`${STATIC}/index.json`))
  return {
    mode: 'static',
    scenarios: async () => (await idx()).scenarios,
    policies: async () => (await idx()).policies,
    network: (s) => getJson(`${STATIC}/${s}/network.json`),
    trace: (s, p, seed) => getJson(`${STATIC}/${s}/trace_${p}_${seed}.json`),
    compare: async (s, policies) => {
      const all = await getJson<CompareResult>(`${STATIC}/${s}/compare.json`)
      return { ...all, policies: all.policies.filter((p) => policies.includes(p)) }
    },
  }
}

export async function detectSource(): Promise<DataSource> {
  // GitHub Pages derlemesi: API aranmaz, doğrudan statik demo.
  if (import.meta.env.VITE_STATIC_ONLY === '1') return staticSource()
  try {
    const ctrl = new AbortController()
    const timer = setTimeout(() => ctrl.abort(), 2500)
    const r = await fetch(`${API}/api/health`, { signal: ctrl.signal })
    clearTimeout(timer)
    if (r.ok && (await r.json())?.mode === 'live') return liveSource
  } catch {
    /* API yok: statik demo */
  }
  return staticSource()
}
