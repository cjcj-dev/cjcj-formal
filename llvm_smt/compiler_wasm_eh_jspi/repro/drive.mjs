// outer() runs on a fiber and calls a plain JS import, which starts inner() on a second fiber.
import { readFileSync } from 'node:fs';
const module = new WebAssembly.Module(readFileSync(process.argv[2]));
async function scenario(settle) {
  let pending, e;
  const js = {
    nested: () => { pending = WebAssembly.promising(e.inner)(); },
    wait: new WebAssembly.Suspending(() => new Promise(settle)),
  };
  e = new WebAssembly.Instance(module, { js }).exports;
  const sp = e.__stack_pointer, before = sp.value;
  await WebAssembly.promising(e.outer)();
  await pending;
  return { restored: sp.value === before, inFreedSlab: e.in_freed_slab(sp.value) === 1 };
}
const resolved = await scenario(ok => setTimeout(ok, 20));
const rejected = await scenario((_, fail) => setTimeout(() => fail(new Error('rejected')), 20));
console.log(JSON.stringify({ resolved, rejected }));
