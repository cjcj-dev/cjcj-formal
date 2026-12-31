// Parse the JS and the generator's JS templates as data. Never evaluate checkout code.
'use strict';
const fs = require('node:fs');
const {WASI} = require('node:wasi');
const assert = require('node:assert/strict');
let acorn;
try { acorn = require('internal/deps/acorn/acorn/dist/acorn'); }
catch { acorn = require('acorn'); }

const [sdk, adapter, plugin] = process.argv.slice(2).map(p => fs.readFileSync(p, 'utf8'));
const native = new WASI({version:'preview1',returnOnExit:true}).wasiImport;
const W = 'wasi_snapshot_preview1.';
function templates(text, names) {
  const lines = text.split('\n'), result = lines.map(() => '');
  for (const name of names) {
    const start = lines.findIndex(s => new RegExp('^private (?:let|const) '+name+'\\s*=\\s*"""').test(s));
    const end = lines.indexOf('"""',start+1);
    assert(start >= 0 && end > start, 'missing template '+name);
    for (let i=start+1; i<end; ++i) result[i] = lines[i];
  }
  return result.join('\n');
}
const glue = templates(adapter,['jsAdapterRuntime','jsAdapterImports','jsAdapterLoader','jsAdapterCommand']);
const runner = templates(plugin,['NODE_RUNNER']);
function parse(text) {
  return acorn.parse(text,{ecmaVersion:'latest', sourceType:'module', locations:true});
}
function find(node, type, test = () => true) {
  const out = [];
  function visit(n) {
    if (!n || typeof n !== 'object') return;
    if (n.type === type && test(n)) out.push(n);
    for (const [k,v] of Object.entries(n)) if (k !== 'loc') visit(v);
  }
  visit(node);
  return out;
}
function one(items, what) {
  assert.equal(items.length,1,'expected exactly one '+what);
  return items[0];
}
const fn = (tree,name) => one(find(tree,'FunctionDeclaration',n=>n.id?.name===name),name);
const variable = (tree,name) => one(find(tree,'VariableDeclarator',n=>n.id.name===name),name).init;
const returned = f => one(f.body.body.filter(n=>n.type==='ReturnStatement'),'return in '+f.id.name).argument;
const code = (src,n) => src.slice(n.start,n.end).replace(/\s+/g,'');
function requireCode(src,n,...parts) {
  const actual = code(src,n);
  for (const part of parts) assert(actual.includes(part),'unrecognized host wiring near '+part);
}
function signature(src,f,site) {
  assert(['FunctionExpression','ArrowFunctionExpression','FunctionDeclaration'].includes(f.type)
         && !f.async && !f.generator,'non-callable or asynchronous import at '+site);
  const params = f.params.map(p => {
    const name = p.type==='AssignmentPattern' ? p.left.name : p.name;
    if (p.type==='RestElement') return '...';
    assert(name,'unknown parameter at '+site);
    return name;
  });
  const returns = f.body.type!=='BlockStatement' || find(f.body,'ReturnStatement',r=>r.argument).length>0;
  return {params,site,returns};
}
function members(src,obj,namespace,tree,spread={}) {
  assert.equal(obj.type,'ObjectExpression');
  const out = Object.create(null);
  for (const p of obj.properties) {
    if (p.type==='SpreadElement') {
      const base = spread[p.argument.name];
      assert(base,'unrecognized spread');
      Object.assign(out,base);
      continue;
    }
    assert.equal(p.kind,'init');
    assert(!p.computed || p.key.type==='Literal');
    const key = namespace+(p.key.name ?? p.key.value);
    let f = p.value;
    if (f.type==='Identifier') f = fn(tree,f.name);
    if (f.type==='MemberExpression' && f.object.name==='workers') f = fn(fn(tree,'workerPool'),f.property.name);
    const rec = signature(src,f,p.loc.start.line);
    out[key] = rec;
  }
  return out;
}
// wasm32-js has one host namespace, cj. Any WASI name, object or polyfill is a defect.
function noWasi(src,tree,what) {
  const hit = src.match(/wasi_snapshot_preview1|standaloneWasi|wasiImport|poll_oneoff|\bfd_(?:write|read|fdstat_get)\b/);
  assert(!hit,what+' contains a WASI polyfill: '+hit?.[0]);
}
function browser(src) {
  const tree = parse(src), run = fn(tree,'runWasmProgramNow');
  noWasi(src,tree,'browser SDK');
  requireCode(src,run,'cj=makeCjHost(','merged={...imports,cj:{...cj,...imports.cj}}',
    'WebAssembly.instantiate(module,merged)','imports:merged');
  return members(src,returned(fn(tree,'makeCjHost')),'cj.',tree);
}
function generated(src) {
  const tree = parse(src), imp = fn(tree,'importsFor');
  noWasi(src,tree,'generated adapter');
  requireCode(src,imp,"constcj=ns('cj')",'Object.assign(cj,makeCjHost(options,',"constenv=ns('env')",
    'Object.assign(ns(k),values)',"if(threads){","if(f.op==='import')","ns(f.row[3])[f.symbol]=hostBinding(f,fn)",'returnimports;');
  requireCode(src,fn(tree,'hostBinding'),'constfn=(...raw)=>','returnconvert(...raw)');
  requireCode(src,tree,'WebAssembly.instantiate(moduleObject,awaitimportsFor(options))',
    'WebAssembly.instantiate(moduleObject,awaitimportsFor(packet))');
  const extra = {};
  for (const call of find(imp,'CallExpression',n=>code(src,n.callee)==='Object.assign')) {
    const [dest,obj] = call.arguments;
    if (obj.type!=='ObjectExpression') continue;
    const ns = dest.name==='env' ? 'env' : dest.arguments[0].value;
    Object.assign(extra,members(src,obj,ns+'.',tree));
  }
  for (const a of find(imp,'AssignmentExpression',a=>a.left.object?.name==='env' && !a.left.computed)) {
    assert.equal(a.right.name,'hostTag');
    extra['env.'+a.left.property.name] = {tag:true,site:a.loc.start.line};
  }
  return {cj:members(src,returned(fn(tree,'makeCjHost')),'cj.',tree),extra};
}
function plugins(src) {
  const tree = parse(src), run = fn(tree,'run'), result = {};
  requireCode(src,run,"module!=='wasi_snapshot_preview1'","kind!=='function'",
    '!Object.hasOwn(wasi.wasiImport,name)','imports[name]=allowed.has(name)?wasi.wasiImport[name]:()=>76',
    'newWebAssembly.Instance(mod,{wasi_snapshot_preview1:imports})');
  requireCode(src,run, 'wasi.wasiImport.fd_write(fd,vec,count,out)',
    'wasi.wasiImport.fd_close(fd)','wasi.wasiImport[op](fd,...args)');
  const allowed = variable(tree,'allowed');
  assert.equal(allowed.callee.name,'Set');
  for (const e of allowed.arguments[0].elements) {
    const name = e.value;
    assert(Object.hasOwn(native,name) && typeof native[name]==='function','unknown Node WASI member '+name);
    result[W+name] = {native:native[name].length,site:e.loc.start.line};
  }
  // The optional bounded-stdio path must work in addition to the plain runner.
  for (const a of find(run,'AssignmentExpression',a=>a.left.object?.name==='imports')) {
    const prop = a.left.property.name;
    if (a.left.computed && prop==='name') continue;
    const keys = a.left.computed ? one(find(run,'ForOfStatement',n=>n.left.declarations[0].id.name===prop),'wrapper loop')
      .right.elements.map(e=>e.value) : [prop];
    const rec = signature(src,a.right,a.loc.start.line);
    for (const key of keys) {
      if (result[W+key]) Object.assign(result[W+key],rec);
    }
  }
  return result;
}
const g = generated(glue), cjText = src => code(src,fn(parse(src),'makeCjHost'));
assert.equal(cjText(sdk),cjText(glue),'SDK and generated adapter makeCjHost differ');
const modes = {sdkCj:browser(sdk), adapterCj:g.cj, adapterEnv:g.extra, pluginHost:plugins(runner)};
const mutants = [], rejected = [];
function edit(src,start,end,text) { return src.slice(0,start)+text+src.slice(end); }
function mutate(src,mode,get) {
  for (const p of returned(fn(parse(src),'makeCjHost')).properties) {
    const name = p.key.name ?? p.key.value;
    if (p.shorthand) continue;
    mutants.push([mode,'cj.'+name,'missing',get(edit(src,p.key.start,p.key.end,'removed_'+name))]);
    const params = p.value.params;
    const text = params.length
      ? edit(src,params.length===1 ? params[0].start : params.at(-2).end,params.at(-1).end,'')
      : edit(src,src.indexOf('(',p.key.end)+1,src.indexOf('(',p.key.end)+1,'unexpected');
    mutants.push([mode,'cj.'+name,'arity',get(text)]);
  }
}
mutate(sdk,'sdkCj',browser);
mutate(glue,'adapterCj',s=>generated(s).cj);
for (const e of variable(parse(runner),'allowed').arguments[0].elements) {
  if (['poll_oneoff','clock_time_get','random_get','sched_yield','fd_fdstat_get'].includes(e.value)) {
    mutants.push(['pluginHost',W+e.value,'missing',plugins(edit(runner,e.start,e.end,"'fd_read'"))]);
  }
}
// A polyfill that comes back in either host must be rejected while parsing.
for (const [name,src,get] of [['sdk',sdk,browser],['adapter',glue,generated]]) {
  for (const text of ['\nconst standaloneWasi = {};\n','\nconst x = {wasi_snapshot_preview1:{}};\n',
                      '\nfunction poll_oneoff() { return 0; }\n']) {
    try { get(src+text); } catch (e) { rejected.push(name+': '+e.message); continue; }
    assert.fail('polyfill accepted in '+name);
  }
}
console.log(JSON.stringify({modes,mutants,rejected}));
