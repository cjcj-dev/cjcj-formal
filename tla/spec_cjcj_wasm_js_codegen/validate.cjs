"use strict";
const assert = require("node:assert/strict");
const {wasm, lo, hi, start} = JSON.parse(require("node:fs").readFileSync(0, "utf8"));
const W = WebAssembly;
const code = Buffer.from(wasm,"base64");
const mod = new W.Module(code);
const e = new W.Instance(mod,{cj:{print(){},panic(){throw Error("panic")}}}).exports;
const base = e.heap.value;
assert.equal(base % 16,0);
const bytes = new Uint8Array(e.memory.buffer);
const data = new DataView(e.memory.buffer);
const read = i => data.getUint32(i,true);
let scalars = 0;
for (let r = 0; r <= 0x10ffff; r++) {
  if (r >= 0xd800 && r < 0xe000) {
    assert.throws(() => e.fnRuneToStr(r),W.RuntimeError);
    continue;
  }
  // No live objects cross iterations. Reuse the same bump arena.
  e.heap.value = base;
  const str = e.fnRuneToStr(r);
  const expected = Buffer.from(String.fromCodePoint(r),"utf8");
  const raw = read(str), first = raw + 8 + read(str + 4);
  assert.equal(read(str+8),expected.length);
  assert.equal(read(raw),expected.length);
  assert.equal(read(raw+4),1);
  for (let j=0; j<expected.length; j++) assert.equal(bytes[first+j],expected[j]);
  scalars++;
}
assert.equal(scalars,1112064);
for (const bad of [-1,0x110000,0x80000000]) assert.throws(()=>e.fnRuneToStr(bad),W.RuntimeError);
for (const bad of [-1n,0x100000000n,0xffffffffn]) {
  assert.throws(()=>e.fnRawArrayNew(bad,8),W.RuntimeError);
}
e.heap.value = base;
for (const n of [0,1,7,8,9,65535,65536,lo*65536]) {
  const ptr = e.heap.value;
  assert.equal(e.fnAlloc(n),ptr);
  assert.equal(ptr%8,0);
  const end = ptr+Math.max(8,Math.ceil(n/8)*8);
  assert.equal(e.heap.value,end);
  assert.equal(e.memory.buffer.byteLength,Math.max(lo,Math.ceil(end/65536))*65536);
  assert.ok(new Uint8Array(e.memory.buffer,ptr,end-ptr).every(x=>x===0));
}
for (const n of [0xffffffff,0xfffffff8,hi*65536]) {
  const ptr = e.heap.value;
  assert.throws(()=>e.fnAlloc(n),W.RuntimeError);
  assert.equal(e.heap.value,ptr);
}
const magic = Buffer.from([0,97,115,109,1,0,0,0]);
function leb(n,signed=false) {
  const out = [];
  while (n >= (signed?64:128)) { out.push(128|(n&127)); n >>>= 7; }
  return Buffer.from([...out,n]);
}
const join = (...parts) => Buffer.concat(parts.map(x=>Buffer.from(x)));
const sized = x => join(leb(x.length),x);
const section = (id,x) => join([id],sized(x));
// Minimal builder witness. The final byte of the active segment is
// exactly one byte beyond initial memory. Instantiation precedes alloc.
const len = lo*65536-start+1;
const seg = section(11,join([1,0,65],leb(start,true),[11],sized(Buffer.alloc(len))));
function withPages(pages) {
  const limits = section(5,join([1,1],leb(pages),leb(hi)));
  return new W.Module(join(magic,limits,seg));
}
assert.throws(()=>new W.Instance(withPages(lo)),W.RuntimeError);
new W.Instance(withPages(lo+1));

// One (i32)->() tag and one ()->i32 function. Check delivery of the
// payload and rejection of mismatched label types and invalid depths.
function handler(body) {
  const code = sized(join([0],body,[11]));
  return join(magic,section(1,[2,96,1,127,0,96,0,1,127]),section(3,[1,1]),
              section(13,[1,0,0]),section(7,[1,1,102,0,0]),section(10,join([1],code)));
}
const legacy = handler([6,127,65,7,8,0,7,0,11]);
const table = (depth,t=127) => handler([2,t,31,64,1,0,0,depth,65,7,8,0,11,0,11]);
const supported=[];
for (const [name,bin] of [["legacy",legacy],["try_table",table(0)]]) {
  if (W.validate(bin)) {
    assert.equal(new W.Instance(new W.Module(bin)).exports.f(),7);
    supported.push(name);
  }
}
assert.ok(supported.length);
if (process.execArgv.includes("--experimental-wasm-exnref")) assert.ok(supported.includes("try_table"));
assert.ok(!W.validate(table(2)));
assert.ok(!W.validate(handler([2,126,31,64,1,0,0,0,65,7,8,0,11,0,11,167])));
assert.ok(!W.validate(handler([65,1,66,1,106])));

// Stack witness for a Unit initializer and an i64 main. The only
// difference between variants is a drop after each initializer call.
function wrapper(n,drop) {
  const types = section(1,[2,96,0,1,127,96,0,1,126]);
  const funcs = section(3,[3,0,1,1]);
  const initCalls = Array.from({length:n},()=>drop?[16,0,26]:[16,0]).flat();
  return join(magic,types,funcs,section(10,join([3,4,0,65,0,11,4,0,66,7,11],
        sized(join([0],initCalls,[16,1,11])))));
}
assert.ok(W.validate(wrapper(0,false)));
for (const n of [1,2]) {
  assert.ok(!W.validate(wrapper(n,false)));
  assert.ok(W.validate(wrapper(n,true)));
}
process.stdout.write(JSON.stringify({scalars,eh:supported.join("/"),len,start,lo}));
