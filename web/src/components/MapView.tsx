import { useEffect, useRef } from 'react'
import * as maplibregl from 'maplibre-gl'
import type { GeoJSONSource, StyleSpecification, MapLayerMouseEvent } from 'maplibre-gl'
import 'maplibre-gl/dist/maplibre-gl.css'
// MapLibre 6 işçisi ayrı bir ES modülü: Vite paketleyip adresini verir.
import workerUrl from 'maplibre-gl/dist/maplibre-gl-worker.mjs?worker&url'
import type { Network } from '../types'
import type { Playback } from '../playback'
import type { Clock } from '../clock'
import { CLOSED_COLOR, HOSPITAL_COLOR, KIND_COLOR, KIND_LABEL, STATE_LABEL, trafficColor } from '../labels'

interface Props {
  net: Network
  playback: Playback | null
  clock: Clock
  basemap: boolean
  dark: boolean
  onSelectIncident?: (id: number) => void
  /** Haritaya dokunulunca (elle çağrı için konum seçimi). */
  onPick?: (lon: number, lat: number) => void
  pick?: [number, number] | null
  compact?: boolean
}

maplibregl.setWorkerUrl(workerUrl)

type FC = import('geojson').FeatureCollection
const empty: FC = { type: 'FeatureCollection', features: [] }

function style(basemap: boolean, dark: boolean): StyleSpecification {
  const sources: StyleSpecification['sources'] = {}
  const layers: StyleSpecification['layers'] = [
    { id: 'bg', type: 'background', paint: { 'background-color': dark ? '#1f1f1f' : '#f4f3ef' } },
  ]
  if (basemap) {
    sources.osm = {
      type: 'raster',
      tiles: ['https://tile.openstreetmap.org/{z}/{x}/{y}.png'],
      tileSize: 256,
      maxzoom: 19,
      attribution: '© OpenStreetMap katkıcıları',
    }
    layers.push({
      id: 'osm',
      type: 'raster',
      source: 'osm',
      paint: { 'raster-opacity': dark ? 0.35 : 0.6, 'raster-saturation': -0.8 },
    })
  }
  return { version: 8, sources, layers }
}

function roadsFC(net: Network): FC {
  return {
    type: 'FeatureCollection',
    features: net.edges.map(([u, v, main, geom]) => ({
      type: 'Feature',
      properties: { main },
      geometry: { type: 'LineString', coordinates: geom && geom.length > 1 ? geom : [net.nodes[u], net.nodes[v]] },
    })),
  }
}

// Ana caddeler (trafik renklendirmesi için) ve kenar anahtarı → geometri.
function arterialFC(net: Network): FC {
  return {
    type: 'FeatureCollection',
    features: net.edges
      .filter((e) => e[2] === 1)
      .map(([u, v, , geom]) => ({
        type: 'Feature',
        properties: {},
        geometry: { type: 'LineString', coordinates: geom && geom.length > 1 ? geom : [net.nodes[u], net.nodes[v]] },
      })),
  }
}

const edgeGeomCache = new WeakMap<Network, Map<string, [number, number][]>>()
function edgeGeom(net: Network, u: number, v: number): [number, number][] {
  let c = edgeGeomCache.get(net)
  if (!c) {
    c = new Map()
    for (const [a, b, , geom] of net.edges) c.set(`${a}-${b}`, geom && geom.length > 1 ? geom : [net.nodes[a], net.nodes[b]])
    edgeGeomCache.set(net, c)
  }
  return c.get(`${Math.min(u, v)}-${Math.max(u, v)}`) ?? [net.nodes[u], net.nodes[v]]
}

function bounds(net: Network): [[number, number], [number, number]] {
  let [x0, y0, x1, y1] = [Infinity, Infinity, -Infinity, -Infinity]
  for (const [x, y] of net.nodes) {
    x0 = Math.min(x0, x)
    y0 = Math.min(y0, y)
    x1 = Math.max(x1, x)
    y1 = Math.max(y1, y)
  }
  return [
    [x0, y0],
    [x1, y1],
  ]
}

const kindColorExpr = [
  'match',
  ['get', 'kind'],
  'ambulance',
  KIND_COLOR.ambulance,
  'fire',
  KIND_COLOR.fire,
  'police',
  KIND_COLOR.police,
  '#888',
] as unknown as maplibregl.ExpressionSpecification

export function MapView({ net, playback, clock, basemap, dark, onSelectIncident, onPick, pick, compact }: Props) {
  const el = useRef<HTMLDivElement>(null)
  const map = useRef<maplibregl.Map | null>(null)
  const ready = useRef(false)
  const latest = useRef({ playback, clock, onPick, onSelectIncident, pick })
  latest.current = { playback, clock, onPick, onSelectIncident, pick }

  // Harita bir kez kurulur; ağ, altlık veya tema değişince stil yeniden kurulur.
  useEffect(() => {
    const m = new maplibregl.Map({
      container: el.current!,
      style: style(basemap, dark),
      bounds: bounds(net),
      fitBoundsOptions: { padding: compact ? 12 : 32 },
      attributionControl: basemap ? { compact: true } : false,
      dragRotate: false,
      pitchWithRotate: false,
    })
    m.touchZoomRotate.disableRotation()
    if (!compact) m.addControl(new maplibregl.NavigationControl({ showCompass: false }), 'top-right')
    map.current = m
    // Kullanıcı haritayı oynatmadıkça, kutu boyu değişince (mobilde panel yüklenince) ağa yeniden sığdır.
    let touched = false
    const markTouched = (e: { originalEvent?: unknown }) => {
      if (e.originalEvent) touched = true
    }
    m.on('dragstart', markTouched)
    // Küçük ekranda uzak yakınlıkta istasyon adları üst üste biner: yalnız simge kalsın.
    const syncLabels = () => el.current?.classList.toggle('station-labels-off', m.getZoom() < (compact ? 15 : 13.5))
    m.on('zoomend', syncLabels)
    m.on('load', syncLabels)
    m.on('zoomstart', markTouched)
    m.on('load', () => {
      // Konteyner kurulumda henüz boyutlanmamış olabilir (mobil): ağa yeniden sığdır.
      m.resize()
      m.fitBounds(bounds(net), { padding: compact ? 12 : 32, animate: false })
      const road = dark ? '#5a5a5a' : '#c9c6bd'
      m.addSource('roads', { type: 'geojson', data: roadsFC(net) })
      m.addLayer({
        id: 'roads',
        type: 'line',
        source: 'roads',
        // Gerçek haritada simülasyon ağı altlığın üstünde ince ve yarı saydam durur.
        paint: basemap
          ? { 'line-color': dark ? '#8a8a8a' : '#5b6b7a', 'line-width': 1.5, 'line-opacity': 0.45 }
          : { 'line-color': road, 'line-width': ['case', ['==', ['get', 'main'], 1], 3, 1.5] },
        layout: { 'line-cap': 'round' },
      })
      // Trafik: ana caddeler o saatin hız çarpanına göre yeşil/sarı/kırmızı (trafik yoksa gizli).
      m.addSource('arterials', { type: 'geojson', data: arterialFC(net) })
      m.addLayer({
        id: 'traffic',
        type: 'line',
        source: 'arterials',
        layout: { visibility: 'none', 'line-cap': 'round' },
        paint: { 'line-color': '#2f9e44', 'line-width': 2.5, 'line-opacity': 0.45 },
      })
      m.addSource('closures', { type: 'geojson', data: empty })
      m.addLayer({
        id: 'closures-casing',
        type: 'line',
        source: 'closures',
        paint: { 'line-color': '#ffffff', 'line-width': 8, 'line-opacity': 0.9 },
        layout: { 'line-cap': 'round' },
      })
      m.addLayer({
        id: 'closures',
        type: 'line',
        source: 'closures',
        paint: { 'line-color': CLOSED_COLOR, 'line-width': 5, 'line-dasharray': [1, 0.8] },
      })
      // Kısa yol parçaları uzaktan görünmez: kapatmanın ortasına bir "girilmez" işareti.
      m.addSource('closure-signs', { type: 'geojson', data: empty })
      m.addLayer({
        id: 'closure-signs',
        type: 'circle',
        source: 'closure-signs',
        paint: { 'circle-radius': 7, 'circle-color': CLOSED_COLOR, 'circle-stroke-color': '#ffffff', 'circle-stroke-width': 2 },
      })

      for (const id of ['routes', 'incidents', 'vehicles', 'pick']) m.addSource(id, { type: 'geojson', data: empty })
      const surface = dark ? '#191919' : '#ffffff'
      m.addLayer({
        id: 'routes',
        type: 'line',
        source: 'routes',
        paint: { 'line-color': kindColorExpr, 'line-width': 2, 'line-opacity': 0.8, 'line-dasharray': [2, 1.5] },
      })
      m.addLayer({
        id: 'incidents-halo',
        type: 'circle',
        source: 'incidents',
        filter: ['==', ['get', 'status'], 'waiting'],
        paint: {
          'circle-radius': ['+', ['*', ['get', 'priority'], 1.5], compact ? 6 : 9],
          'circle-color': '#ec4647',
          'circle-opacity': 0.18,
        },
      })
      m.addLayer({
        id: 'incidents',
        type: 'circle',
        source: 'incidents',
        paint: {
          'circle-radius': ['+', ['get', 'priority'], compact ? 2.5 : 4],
          'circle-color': [
            'match',
            ['get', 'status'],
            'waiting',
            '#ec4647',
            'enroute',
            '#f2a600',
            'onscene',
            '#6a4ce2',
            '#888',
          ],
          'circle-stroke-color': surface,
          'circle-stroke-width': 2,
        },
      })
      m.addLayer({
        id: 'vehicles',
        type: 'circle',
        source: 'vehicles',
        filter: ['!=', ['get', 'state'], 'IDLE'],
        paint: {
          'circle-radius': compact ? 4.5 : 6.5,
          'circle-color': kindColorExpr,
          // Dönen araç soluk, devriyedeki polis yarı soluk; görevdekiler tam renk.
          'circle-opacity': ['match', ['get', 'state'], 'RETURNING', 0.55, 'PATROLLING', 0.7, 1],
          'circle-stroke-color': surface,
          'circle-stroke-width': 2,
        },
      })
      if (!compact) {
        // Araç numarası simgenin üstünde, çağrı numarası altında.
        m.addLayer({
          id: 'incident-tags',
          type: 'symbol',
          source: 'incidents',
          layout: { 'icon-image': ['get', 'tag'], 'icon-offset': [0, 17], 'icon-allow-overlap': true, 'icon-ignore-placement': true },
        })
        m.addLayer({
          id: 'vehicle-tags',
          type: 'symbol',
          source: 'vehicles',
          filter: ['!=', ['get', 'state'], 'IDLE'],
          layout: { 'icon-image': ['get', 'tag'], 'icon-offset': [0, -16], 'icon-allow-overlap': true, 'icon-ignore-placement': true },
        })
      }
      m.addLayer({
        id: 'pick',
        type: 'circle',
        source: 'pick',
        paint: {
          'circle-radius': 9,
          'circle-color': 'rgba(0,0,0,0)',
          'circle-stroke-color': dark ? '#efefef' : '#191919',
          'circle-stroke-width': 3,
        },
      })
      ready.current = true
      draw(m, latest.current.playback, latest.current.clock.t)
      drawPick(m, latest.current.pick ?? null)
    })
    m.on('click', (e: maplibregl.MapMouseEvent) => {
      const hit = m.getLayer('incidents') ? m.queryRenderedFeatures(e.point, { layers: ['incidents', 'vehicles'] }) : []
      const f = hit[0]
      if (f?.layer.id === 'incidents' && latest.current.onSelectIncident) {
        latest.current.onSelectIncident(Number(f.properties.id))
        return
      }
      if (f?.layer.id === 'vehicles') {
        const p = f.properties
        new maplibregl.Popup({ closeButton: false, offset: 10 })
          .setLngLat(e.lngLat)
          .setText(`${p.label} · ${p.stateLabel}${p.algorithm ? ` · ${p.algorithm}` : ''}${p.incident ? ` · olay #${p.incident}` : ''}`)
          .addTo(m)
        return
      }
      latest.current.onPick?.(e.lngLat.lng, e.lngLat.lat)
    })
    m.on('mousemove', (e: MapLayerMouseEvent) => {
      const hit = m.getLayer('incidents') ? m.queryRenderedFeatures(e.point, { layers: ['incidents', 'vehicles'] }) : []
      m.getCanvas().style.cursor = hit.length ? 'pointer' : latest.current.onPick ? 'crosshair' : ''
    })
    const ro = new ResizeObserver(() => {
      m.resize()
      if (!touched) m.fitBounds(bounds(net), { padding: compact ? 12 : 32, animate: false })
    })
    ro.observe(el.current!)
    return () => {
      ro.disconnect()
      ready.current = false
      m.remove()
      map.current = null
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [net, basemap, dark, compact])

  useEffect(() => {
    let last = 0
    let timer = 0
    const paint = () => {
      timer = 0
      last = performance.now()
      if (map.current && ready.current) draw(map.current, playback, clock.t)
    }
    paint()
    // Saniyede en çok ~30 çizim; atlanan son kare kısa bir gecikmeyle çizilir.
    const off = clock.subscribe(() => {
      const wait = FRAME_MS - (performance.now() - last)
      if (wait <= 0) {
        if (timer) window.clearTimeout(timer)
        paint()
      } else if (!timer) timer = window.setTimeout(paint, wait)
    })
    return () => {
      off()
      if (timer) window.clearTimeout(timer)
    }
  }, [playback, clock])

  useEffect(() => {
    if (map.current && ready.current) drawPick(map.current, pick ?? null)
  }, [pick])

  return <div ref={el} className="map" role="region" aria-label="Simülasyon haritası" />
}

const FRAME_MS = 30

// Haritadaki numaralar (v1'deki gibi A3, Ç7). Yazı tipi sunucusu gerekmesin diye
// etiketler tarayıcıda çizilip simge olarak eklenir.
const KIND_LETTER: Record<string, string> = { ambulance: 'A', fire: 'İ', police: 'P' }
function ensureTag(m: maplibregl.Map, text: string, color: string): string {
  const id = `tag-${text}`
  if (m.hasImage(id)) return id
  const r = 2
  const c = document.createElement('canvas')
  const ctx = c.getContext('2d')!
  const font = `700 ${10 * r}px Inter, system-ui, sans-serif`
  ctx.font = font
  c.width = Math.ceil(ctx.measureText(text).width) + 7 * r
  c.height = 14 * r
  ctx.font = font
  ctx.fillStyle = 'rgba(255,255,255,0.92)'
  ctx.beginPath()
  ctx.roundRect(0, 0, c.width, c.height, 4 * r)
  ctx.fill()
  ctx.fillStyle = color
  ctx.textAlign = 'center'
  ctx.textBaseline = 'middle'
  ctx.fillText(text, c.width / 2, c.height / 2 + r / 2)
  m.addImage(id, ctx.getImageData(0, 0, c.width, c.height), { pixelRatio: r })
  return id
}

// Seyrek değişen katmanlar yalnızca içerikleri değişince güncellenir.
const lastDrawn = new WeakMap<maplibregl.Map, Record<string, string>>()
function changed(m: maplibregl.Map, layer: string, key: string): boolean {
  let c = lastDrawn.get(m)
  if (!c) lastDrawn.set(m, (c = {}))
  if (c[layer] === key) return false
  c[layer] = key
  return true
}

function drawPick(m: maplibregl.Map, pick: [number, number] | null) {
  ;(m.getSource('pick') as GeoJSONSource | undefined)?.setData(
    pick ? { type: 'FeatureCollection', features: [{ type: 'Feature', properties: {}, geometry: { type: 'Point', coordinates: pick } }] } : empty,
  )
}

function draw(m: maplibregl.Map, pb: Playback | null, t: number) {
  const set = (id: string, data: FC) => (m.getSource(id) as GeoJSONSource | undefined)?.setData(data)
  if (!pb) {
    for (const id of ['routes', 'incidents', 'vehicles', 'closures', 'closure-signs']) set(id, empty)
    lastDrawn.delete(m)
    drawStations(m, null, [])
    return
  }
  const net = pb.net
  const active = (pb.trace.closures ?? []).filter(([, , t0, t1]) => t0 <= t && (t1 == null || t1 > t))
  if (changed(m, 'closures', active.map(([u, v]) => `${u}-${v}`).join())) {
    set('closures', {
      type: 'FeatureCollection',
      features: active.map(([u, v, , , name]) => ({ type: 'Feature', properties: { name }, geometry: { type: 'LineString', coordinates: edgeGeom(net, u, v) } })),
    })
    set('closure-signs', {
      type: 'FeatureCollection',
      features: active.map(([u, v]) => {
        const g = edgeGeom(net, u, v)
        return { type: 'Feature', properties: {}, geometry: { type: 'Point', coordinates: g[Math.floor((g.length - 1) / 2)] } }
      }),
    })
  }
  const tr = pb.trace.traffic
  const f = tr?.length ? tr[Math.min(tr.length - 1, Math.max(0, Math.floor(t / 3600)))][0] : null
  if (m.getLayer('traffic') && changed(m, 'traffic', String(f))) {
    if (f != null) {
      m.setLayoutProperty('traffic', 'visibility', 'visible')
      m.setPaintProperty('traffic', 'line-color', trafficColor(f))
    } else m.setLayoutProperty('traffic', 'visibility', 'none')
  }
  const vs = pb.vehicles(t)
  set('vehicles', {
    type: 'FeatureCollection',
    features: vs.map((v) => ({
      type: 'Feature',
      properties: {
        id: v.id,
        kind: v.kind,
        state: v.state,
        label: `${KIND_LABEL[v.kind]} #${v.id}`,
        tag: v.state === 'IDLE' ? '' : ensureTag(m, `${KIND_LETTER[v.kind]}${v.id}`, KIND_COLOR[v.kind]),
        stateLabel: STATE_LABEL[v.state],
        algorithm: pb.tripAlgorithm(v.id, t) ?? '',
        incident: v.incident ?? '',
      },
      geometry: { type: 'Point', coordinates: v.pos },
    })),
  })
  set('routes', {
    type: 'FeatureCollection',
    features: vs
      .filter((v) => v.remaining && v.remaining.length > 1)
      .map((v) => ({
        type: 'Feature',
        properties: { kind: v.kind },
        geometry: { type: 'LineString', coordinates: v.remaining! },
      })),
  })
  const incs = pb.incidents(t).sort((a, b) => a.rec.priority - b.rec.priority)
  if (changed(m, 'incidents', incs.map((i) => `${i.rec.id}:${i.rec.node}:${i.rec.priority}:${i.status}`).join())) {
    set('incidents', {
      type: 'FeatureCollection',
      features: incs.map((i) => ({
        type: 'Feature',
        properties: { id: i.rec.id, status: i.status, priority: i.rec.priority, tag: ensureTag(m, `Ç${i.rec.id}`, '#191919') },
        geometry: { type: 'Point', coordinates: pb.coord(i.rec.node) },
      })),
    })
  }
  drawStations(m, pb, vs)
}

// İstasyonlar HTML işaretçisi: tipine göre simge, adı ve boştaki araç sayısı her zaman görünür.
const STATION_ICON: Record<string, string> = {
  // 112: haç
  ambulance: '<path d="M9 3h6v6h6v6h-6v6H9v-6H3V9h6z"/>',
  // itfaiye: alev
  fire: '<path d="M12 2c1 4 6 6 6 12a6 6 0 0 1-12 0c0-3 2-5 3-6 0 2 1 3 2 3 0-4-1-6 1-9z"/>',
  // polis: kalkan
  police: '<path d="M12 2l8 3v6c0 5-3.5 9-8 11-4.5-2-8-6-8-11V5z"/>',
  mixed: '<path d="M3 21V9l9-6 9 6v12h-6v-7H9v7z"/>',
  // hastane: H
  hospital: '<path d="M5 3h4v7h6V3h4v18h-4v-7H9v7H5z"/>',
}
const stationMarkers = new WeakMap<maplibregl.Map, { key: string; items: { el: HTMLElement; node: number; total: number }[]; markers: maplibregl.Marker[] }>()

const stationKeys = new WeakMap<Playback, { key: string; homeOf: Map<number, number> }>()
function stationInfo(pb: Playback) {
  let s = stationKeys.get(pb)
  if (!s) {
    s = {
      key: JSON.stringify(pb.trace.stations) + JSON.stringify(pb.trace.hospitals ?? []) + pb.trace.vehicles.length,
      homeOf: new Map(pb.trace.vehicles.map((v) => [v.id, v.home])),
    }
    stationKeys.set(pb, s)
  }
  return s
}

function drawStations(m: maplibregl.Map, pb: Playback | null, vs: { kind: string; state: string; id: number }[]) {
  const key = pb ? stationInfo(pb).key : ''
  let cur = stationMarkers.get(m)
  if (!cur || cur.key !== key) {
    cur?.markers.forEach((mk) => mk.remove())
    cur = { key, items: [], markers: [] }
    for (const st of pb?.trace.stations ?? []) {
      const kinds = Object.keys(st.vehicles)
      const kind = kinds.length === 1 ? kinds[0] : 'mixed'
      const color = kind === 'mixed' ? '#444' : KIND_COLOR[kind as keyof typeof KIND_COLOR]
      const total = Object.values(st.vehicles).reduce((a, b) => a + b, 0)
      const el = document.createElement('div')
      el.className = 'station-marker'
      el.innerHTML =
        `<span class="station-icon" style="background:${color}"><svg viewBox="0 0 24 24" aria-hidden="true">${STATION_ICON[kind]}</svg></span>` +
        `<span class="station-label"><b></b><small></small></span>`
      el.querySelector('b')!.textContent = (st.name || 'İstasyon') + (st.source ? '' : ' (örnek)')
      if (!st.source) el.classList.add('sample')
      // Dokununca adı göster/gizle (adların gizli olduğu uzak yakınlıkta).
      el.addEventListener('click', (e) => {
        e.stopPropagation()
        el.classList.toggle('show')
      })
      el.title = `${st.name} (${st.source ? 'OpenStreetMap: gerçek tesis' : 'örnek konum'}): ` + kinds.map((k) => `${st.vehicles[k]} ${KIND_LABEL[k as keyof typeof KIND_LABEL].toLowerCase()}`).join(', ')
      const mk = new maplibregl.Marker({ element: el, anchor: 'center' }).setLngLat(pb!.coord(st.node)).addTo(m)
      cur.items.push({ el, node: st.node, total })
      cur.markers.push(mk)
    }
    // Hastaneler: ambulans istasyonuyla aynı yerdeyse istasyon simgesine "hastane" eklenir,
    // değilse ayrı bir H işaretçisi konur.
    const stationAt = new Map(cur.items.map((it) => [it.node, it.el]))
    for (const h of pb?.trace.hospitals ?? []) {
      const title = `${h.name}: hastane, aynı anda ${h.capacity} ambulanstan hasta devralır` +
        (h.specialties.length ? ` (birimler: ${h.specialties.join(', ')})` : '')
      const same = stationAt.get(h.node)
      if (same) {
        same.classList.add('with-hospital')
        same.title = `${title}. ${same.title}`
        const badge = document.createElement('span')
        badge.className = 'hospital-badge'
        badge.style.background = HOSPITAL_COLOR
        badge.innerHTML = `<svg viewBox="0 0 24 24" aria-hidden="true">${STATION_ICON.hospital}</svg>`
        same.querySelector('.station-icon')!.after(badge)
        continue
      }
      const el = document.createElement('div')
      el.className = 'station-marker hospital-marker'
      el.innerHTML =
        `<span class="station-icon" style="background:${HOSPITAL_COLOR}"><svg viewBox="0 0 24 24" aria-hidden="true">${STATION_ICON.hospital}</svg></span>` +
        `<span class="station-label"><b></b><small>hastane</small></span>`
      el.querySelector('b')!.textContent = h.name + (h.source ? '' : ' (örnek)')
      el.title = title
      el.addEventListener('click', (e) => {
        e.stopPropagation()
        el.classList.toggle('show')
      })
      cur.markers.push(new maplibregl.Marker({ element: el, anchor: 'center' }).setLngLat(pb!.coord(h.node)).addTo(m))
    }
    stationMarkers.set(m, cur)
  }
  if (!pb) return
  const { homeOf } = stationInfo(pb)
  for (const it of cur.items) {
    const mine = vs.filter((v) => homeOf.get(v.id) === it.node)
    const idle = mine.filter((v) => v.state === 'IDLE').length
    const patrol = mine.filter((v) => v.state === 'PATROLLING').length
    const text = `${idle}/${it.total} araç boşta` + (patrol ? `, ${patrol} devriyede` : '')
    const small = it.el.querySelector('small')!
    if (small.textContent !== text) small.textContent = text
  }
}
