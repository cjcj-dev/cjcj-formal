// usage: node --no-warnings run_wasi.mjs file.wasm
import { readFile } from 'node:fs/promises';
import { WASI } from 'node:wasi';
const wasi = new WASI({ version: 'preview1', args: ['t'], env: {}, returnOnExit: true });
const mod = await WebAssembly.compile(await readFile(process.argv[2]));
const imports = { ...wasi.getImportObject() };
for (const i of WebAssembly.Module.imports(mod)) {
  imports[i.module] ??= {};
  if (!(i.name in imports[i.module])) console.error('missing import', i.module, i.name, i.kind);
}
const inst = await WebAssembly.instantiate(mod, imports);
process.exitCode = wasi.start(inst);
