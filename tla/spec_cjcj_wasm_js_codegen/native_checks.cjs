"use strict";
const assert = require("node:assert/strict");
const fs = require("node:fs");
const W = WebAssembly;
const read = key => fs.readFileSync(key+".wasm");
const imports = {cj:{print(){},panic(){throw Error("panic")}}};
function instance(key) {
  return new W.Instance(new W.Module(read(key)),imports).exports;
}
async function test() {
  assert.equal(instance("plain").main(),7n);
  const result = {};
  try { new W.Module(read("init")); }
  catch (err) {
    if (!(err instanceof W.CompileError) || !/stack|fallthru/.test(err.message)) throw err;
    result.init = true;
  }
  result.abs = instance("abs").probe() === -7;
  result.collision = typeof instance("collision").memory === "function";
  try { instance("div").probe(); }
  catch (err) {
    if (err.message !== "panic") throw err;
    result.div = true;
  }
  try { instance("oversize"); }
  catch (err) {
    if (!(err instanceof W.RuntimeError) || !/data segment/.test(err.message)) throw err;
    result.data = true;
  }
  const glue = await import(require("node:url").pathToFileURL(process.cwd()+"/glue.mjs").href);
  const api = await glue.load(read("glue"));
  result.glue = api.instance instanceof W.Instance && api.instance.exports.instance() === 7;
  const e = instance("native");
  const buf = new DataView(e.memory.buffer);
  for (const r of [0,127,128,2047,2048,0xd7ff,0xe000,65535,65536,0x10ffff]) {
    const str = e.fnRuneToStr(r), raw = buf.getUint32(str,true)+8;
    assert.deepEqual(Buffer.from(e.memory.buffer,raw,buf.getUint32(str+8,true)),Buffer.from(String.fromCodePoint(r)));
  }
  assert.throws(()=>e.fnRuneToStr(0xd800),W.RuntimeError);
  assert.throws(()=>e.fnAlloc(-1),W.RuntimeError);
  process.stdout.write(JSON.stringify(result));
}
test().catch(err=>{console.error(err);process.exitCode=1;});
