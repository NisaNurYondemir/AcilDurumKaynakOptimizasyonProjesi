// Tarayıcıdaki Python için gerekli dosyaları public/ altına hazırlar:
//   public/pyodide/  Pyodide çekirdeği (npm paketinden)
//   public/py/app.zip  acil_dispatch + senaryolar + yol ağı + networkx + PyYAML
import { cpSync, mkdirSync } from 'node:fs'
import { execFileSync } from 'node:child_process'
import { dirname, resolve } from 'node:path'
import { fileURLToPath } from 'node:url'

const web = resolve(dirname(fileURLToPath(import.meta.url)), '..')
const root = resolve(web, '..')
const src = resolve(web, 'node_modules/pyodide')
const dst = resolve(web, 'public/pyodide')
mkdirSync(dst, { recursive: true })
for (const f of ['pyodide.mjs', 'pyodide.asm.mjs', 'pyodide.asm.wasm', 'python_stdlib.zip', 'pyodide-lock.json']) {
  cpSync(resolve(src, f), resolve(dst, f))
}
const python = process.env.PYTHON ?? 'python3'
execFileSync(python, ['-m', 'acil_dispatch.web.bundle', '--out', resolve(web, 'public/py/app.zip')], {
  cwd: root,
  stdio: 'inherit',
})
