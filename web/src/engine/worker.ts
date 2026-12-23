/// <reference lib="webworker" />
// Python motoru bu Web Worker'da çalışır (Pyodide). Arayüz donmaz.
// Mesaj: { id, method, args } → { id, ok, result } veya { id, ok: false, error }

type PyodideAPI = {
  runPython: (code: string) => unknown
  unpackArchive: (buf: ArrayBuffer, format: string, opts?: { extractDir?: string }) => void
  globals: { get: (name: string) => (method: string, args: string) => string }
}

const base = new URL('../', self.location.href).href // derlemede assets/ klasörünün bir üstü
let py: PyodideAPI | null = null
let ready: Promise<void> | null = null

async function init(root: string) {
  const mod = await import(/* @vite-ignore */ `${root}pyodide/pyodide.mjs`)
  const pyodide: PyodideAPI = await mod.loadPyodide({ indexURL: `${root}pyodide/` })
  const zip = await fetch(`${root}py/app.zip`, { cache: 'no-cache' })
  if (!zip.ok) throw new Error(`app.zip yüklenemedi (${zip.status})`)
  pyodide.unpackArchive(await zip.arrayBuffer(), 'zip', { extractDir: '/home/pyodide/app' })
  pyodide.runPython(`
import sys, os
sys.path.insert(0, '/home/pyodide/app')
os.chdir('/home/pyodide/app')
from acil_dispatch.web.browser import call as _call
`)
  py = pyodide
}

self.onmessage = async (e: MessageEvent) => {
  const { id, method, args, root } = e.data as { id: number; method: string; args?: unknown; root?: string }
  try {
    if (method === '__init') {
      ready ??= init(root ?? base)
      await ready
      self.postMessage({ id, ok: true, result: null })
      return
    }
    if (!ready) throw new Error('Python motoru başlatılmadı')
    await ready
    const fn = py!.globals.get('_call')
    const out = fn(method, JSON.stringify(args ?? {}))
    self.postMessage({ id, ok: true, result: JSON.parse(out) })
  } catch (err) {
    const msg = err instanceof Error ? err.message : String(err)
    // Python hatasının son satırı kullanıcıya yeterli.
    const last = msg.trim().split('\n').filter(Boolean).pop() ?? msg
    self.postMessage({ id, ok: false, error: last.replace(/^\w+Error: /, '') })
  }
}
