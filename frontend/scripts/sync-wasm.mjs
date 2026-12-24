// Copy web-ifc's WASM binaries into public/ so the browser viewer can load
// them from /wasm/ in dev and in the static deployment build.
import { copyFileSync, existsSync, mkdirSync } from 'node:fs'
import path from 'node:path'

const root = path.resolve(path.dirname(new URL(import.meta.url).pathname.replace(/^\/([A-Za-z]:)/, '$1')), '..')
const src = path.join(root, 'node_modules', 'web-ifc')
const dst = path.join(root, 'public', 'wasm')
mkdirSync(dst, { recursive: true })

for (const name of ['web-ifc.wasm', 'web-ifc-mt.wasm']) {
  const from = path.join(src, name)
  const to = path.join(dst, name)
  if (!existsSync(from)) {
    console.error('missing web-ifc wasm:', from)
    process.exit(1)
  }
  copyFileSync(from, to)
}
console.log('synced web-ifc wasm -> public/wasm')
