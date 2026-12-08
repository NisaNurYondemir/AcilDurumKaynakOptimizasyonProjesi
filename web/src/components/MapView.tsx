import { useEffect, useRef } from 'react'
import * as maplibregl from 'maplibre-gl'
import type { GeoJSONSource, StyleSpecification, MapLayerMouseEvent } from 'maplibre-gl'
import 'maplibre-gl/dist/maplibre-gl.css'
// MapLibre 6 işçisi ayrı bir ES modülü: Vite paketleyip adresini verir.
import workerUrl from 'maplibre-gl/dist/maplibre-gl-worker.mjs?worker&url'
import type { Network } from '../types'
import type { Playback } from '../playback'
import { KIND_COLOR } from '../labels'

interface Props {
  net: Network
  playback: Playback | null
  time: number
  basemap: boolean
  dark: boolean
  onSelectIncident?: (id: number) => void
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
    features: net.edges.map(([u, v, main]) => ({
      type: 'Feature',
      properties: { main },
      geometry: { type: 'LineString', coordinates: [net.nodes[u], net.nodes[v]] },
    })),
  }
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

export function MapView({ net, playback, time, basemap, dark, onSelectIncident, compact }: Props) {
  const el = useRef<HTMLDivElement>(null)
  const map = useRef<maplibregl.Map | null>(null)
  const ready = useRef(false)
  const latest = useRef({ playback, time })
  latest.current = { playback, time }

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
    m.on('load', () => {
      const road = dark ? '#5a5a5a' : '#c9c6bd'
      m.addSource('roads', { type: 'geojson', data: roadsFC(net) })
      m.addLayer({
        id: 'roads',
        type: 'line',
        source: 'roads',
        paint: {
          'line-color': road,
          'line-width': ['case', ['==', ['get', 'main'], 1], 3, 1.5],
        },
        layout: { 'line-cap': 'round' },
      })
      for (const id of ['routes', 'stations', 'incidents', 'vehicles']) m.addSource(id, { type: 'geojson', data: empty })
      const surface = dark ? '#191919' : '#ffffff'
      m.addLayer({
        id: 'routes',
        type: 'line',
        source: 'routes',
        paint: { 'line-color': kindColorExpr, 'line-width': 2, 'line-opacity': 0.8, 'line-dasharray': [2, 1.5] },
      })
      m.addLayer({
        id: 'stations',
        type: 'circle',
        source: 'stations',
        paint: {
          'circle-radius': compact ? 6 : 9,
          'circle-color': surface,
          'circle-stroke-color': kindColorExpr,
          'circle-stroke-width': 3,
        },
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
          'circle-opacity': ['case', ['==', ['get', 'state'], 'RETURNING'], 0.55, 1],
          'circle-stroke-color': surface,
          'circle-stroke-width': 2,
        },
      })
      ready.current = true
      draw(m, latest.current.playback, latest.current.time)
    })
    if (onSelectIncident) {
      m.on('click', 'incidents', (e: MapLayerMouseEvent) => {
        const id = e.features?.[0]?.properties?.id
        if (id != null) onSelectIncident(Number(id))
      })
      m.on('mouseenter', 'incidents', () => (m.getCanvas().style.cursor = 'pointer'))
      m.on('mouseleave', 'incidents', () => (m.getCanvas().style.cursor = ''))
    }
    const ro = new ResizeObserver(() => m.resize())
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
    if (map.current && ready.current) draw(map.current, playback, time)
  }, [playback, time])

  return <div ref={el} className="map" role="region" aria-label="Simülasyon haritası" />
}

function draw(m: maplibregl.Map, pb: Playback | null, t: number) {
  const set = (id: string, data: FC) => (m.getSource(id) as GeoJSONSource | undefined)?.setData(data)
  if (!pb) {
    for (const id of ['routes', 'stations', 'incidents', 'vehicles']) set(id, empty)
    return
  }
  const vs = pb.vehicles(t)
  set('vehicles', {
    type: 'FeatureCollection',
    features: vs.map((v) => ({
      type: 'Feature',
      properties: { id: v.id, kind: v.kind, state: v.state },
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
  set('incidents', {
    type: 'FeatureCollection',
    features: pb
      .incidents(t)
      .sort((a, b) => a.rec.priority - b.rec.priority)
      .map((i) => ({
        type: 'Feature',
        properties: { id: i.rec.id, status: i.status, priority: i.rec.priority },
        geometry: { type: 'Point', coordinates: pb.coord(i.rec.node) },
      })),
  })
  set('stations', {
    type: 'FeatureCollection',
    features: pb.trace.stations.map((s) => {
      const kinds = Object.keys(s.vehicles)
      return {
        type: 'Feature',
        properties: { name: s.name, kind: kinds.length === 1 ? kinds[0] : 'mixed' },
        geometry: { type: 'Point', coordinates: pb.coord(s.node) },
      }
    }),
  })
}
