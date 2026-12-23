import type { EventKind, VehicleKind, VehicleStateCode } from './types'
import type { IncidentStatus } from './playback'

export const KIND_LABEL: Record<VehicleKind, string> = {
  ambulance: 'Ambulans',
  fire: 'İtfaiye',
  police: 'Polis',
}

// Kategorik palet: ilk üç yuva (tüm çiftlerde renk körlüğüne dayanıklı).
export const KIND_COLOR: Record<VehicleKind, string> = {
  police: '#257de0',
  fire: '#f47230',
  ambulance: '#00b894',
}

export const STATE_LABEL: Record<VehicleStateCode, string> = {
  IDLE: 'Boşta',
  DISPATCHED: 'Yolda',
  ON_SCENE: 'Olay yerinde',
  RETURNING: 'Dönüyor',
  TRANSPORTING: 'Hastaneye nakil',
  AT_HOSPITAL: 'Hastanede (hasta devri)',
  PATROLLING: 'Devriyede',
}

export const INCIDENT_STATUS_LABEL: Record<IncidentStatus, string> = {
  waiting: 'Araç bekliyor',
  enroute: 'Araç yolda',
  onscene: 'Ekip olay yerinde',
}

export const PRIORITY_LABEL: Record<number, string> = { 1: 'Düşük', 2: 'Orta', 3: 'Yüksek', 4: 'Kritik' }

export const TYPE_LABEL: Record<string, string> = {
  tibbi_acil: 'Tıbbi acil',
  trafik_kazasi: 'Trafik kazası',
  yangin: 'Yangın',
  asayis: 'Asayiş',
}
export const typeLabel = (t: string) => TYPE_LABEL[t] ?? t.replace(/_/g, ' ')

export const EVENT_LABEL: Record<EventKind, string> = {
  CALL: 'Yeni çağrı',
  ASSIGN: 'Atama',
  REROUTE: 'Dönüşten atama',
  ARRIVE: 'Varış',
  CLEAR: 'Olay kapandı',
  HOME: 'İstasyona döndü',
  ESCALATE: 'Olay büyüdü, ek araç',
  PARTIAL: 'Eksik ekiple işe başlandı',
  RECALL: 'Araç geri çağrıldı',
  TRANSPORT: 'Hastaneye nakil',
  HOSPITAL: 'Hastaneye vardı',
  HANDOVER: 'Hasta devredildi',
  CLOSE: 'Yol kapatıldı',
  REOPEN: 'Yol açıldı',
  DETOUR: 'Kapanan yol, yeni rota',
}

// Trafik yoğunluğu renkleri (hız çarpanına göre): akıcı, yoğun, çok yoğun.
export function trafficColor(f: number): string {
  return f >= 0.85 ? '#2f9e44' : f >= 0.6 ? '#f2a600' : '#e03131'
}
export const CLOSED_COLOR = '#e03131'

// Politika renkleri: kategorik palet sırası (varlığa sabit, sıraya değil).
const POLICY_COLORS = ['#257de0', '#f47230', '#00b894', '#f2a600', '#ee7fac', '#008a17', '#6a4ce2', '#ec4647']
export function policyColor(id: string): string {
  const n = parseInt(id.replace(/\D/g, ''), 10)
  return POLICY_COLORS[(Number.isFinite(n) ? n : 0) % POLICY_COLORS.length]
}

export const HOSPITAL_COLOR = '#c2255c'

export const POLICY_NAME: Record<string, string> = {
  p0: 'P0 Açgözlü',
  p1: 'P1 Öncelikli açgözlü',
  p2: 'P2 Hungarian',
  p3: 'P3 Min-cost flow',
  p4: 'P4 ILP',
}
export const policyName = (id: string) => POLICY_NAME[id] ?? id.toUpperCase()

export const ROUTING_LABEL: Record<string, string> = {
  dijkstra: 'Dijkstra',
  astar: 'A*',
  greedy: 'Greedy (açgözlü)',
  auto: 'Otomatik (en kısa rota)',
  oracle: 'Önbellekli Dijkstra',
}
export const routingLabel = (id: string | null | undefined) => (id ? (ROUTING_LABEL[id] ?? id) : '–')
export const ROUTING_OPTIONS = ['dijkstra', 'astar', 'greedy', 'auto']

export const SCENARIO_LABEL: Record<string, string> = {
  istanbul_v1: 'İstanbul 1 km · v1 kurulumu (8 ambulans, tek merkez)',
  istanbul_cok_tipli: 'İstanbul 2 km · gerçek hastane, itfaiye, karakol',
  demo_cok_tipli: 'Sentetik ızgara (test) · çok tipli',
  ornek_grid: 'Sentetik ızgara (test) · 6 ambulans',
  ornek_grid_yogun: 'Sentetik ızgara (test) · yoğun',
  kadikoy_osm: 'Kadıköy OSM (ağ önbelleği gerekli)',
}
export const scenarioLabel = (id: string, name?: string) => SCENARIO_LABEL[id] ?? name ?? id
