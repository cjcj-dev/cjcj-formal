"""Extract wasm32 link edges. Keep the wasi-libc summary independent of JS."""
import re
from collections import defaultdict
from pathlib import Path

SDK = "sdk/browser-wasm/js/cjc-browser-sdk.mjs"
SEMA = "packages/sema/src/NativeFFI/WasmJS/"
ADAPTER = SEMA + "WasmJsAdapterGenerator.cj"
PLUGIN = "packages/frontend/src/WasmPluginHost.cj"
W = "wasi_snapshot_preview1."
THREAD = "wasi.thread-spawn"
SPAWN = "env.cjw_thread_spawn"


def check(ok, message):
    if not ok:
        raise ValueError(message)


def sig(n, result="i32"):
    return (("i32",) * n, result)


# Preview 1 and the compiler's core Wasm signatures, after wasm32 lowering.
ABI = {W + name: sig(2) for name in (
    "args_get args_sizes_get environ_get environ_sizes_get fd_fdstat_get random_get "
    "clock_res_get fd_prestat_get fd_tell").split()}
ABI.update({
    W+"fd_close": sig(1), W+"fd_sync": sig(1), W+"sched_yield": sig(0),
    W+"fd_write": sig(4), W+"fd_read": sig(4), W+"poll_oneoff": sig(4),
    W+"proc_exit": sig(1, ""), W+"clock_time_get": (("i32","i64","i32"), "i32"),
    W+"fd_seek": (("i32","i64","i32","i32"), "i32"),
    # Native JavaScript host of wasm32-js, 15 functions.
    "cj.write": sig(3), "cj.print": sig(3, ""), "cj.read": sig(3), "cj.clock_wall_ns": ((), "i64"),
    "cj.clock_mono_ns": ((), "i64"), "cj.random_fill": sig(2), "cj.sleep_ms": (("i64",), "i32"),
    "cj.exit": sig(1, ""), "cj.panic": sig(2, ""), "cj.args_count": sig(0), "cj.args_len": sig(1),
    "cj.args_read": sig(2), "cj.env_count": sig(0), "cj.env_len": sig(1), "cj.env_read": sig(2), THREAD: sig(1), SPAWN: sig(1),
    "env.cjw_host_retain": sig(1), "env.cjw_host_release": sig(1, ""),
    "env.cjw_import_release": sig(1, ""),
})
# A C symbol is resolved by libc or a local assembly definition, not automatically
# by the JS host. The summary gives possible P1 dependencies before dead stripping.
LIBC = {name: sig(n) for n, group in [
    (1, "sbrk malloc strlen getenv atexit pthread_detach putchar"),
    (2, "calloc realloc aligned_alloc strcmp strchr strcpy strcat clock_gettime"),
    (3, "memcpy memmove memset strncmp write"), (4, "clock_nanosleep pthread_create")
] for name in group.split()}
LIBC.update({name: sig(1, "") for name in ("free", "exit", "_exit")})
LOWER = {
    "getenv": "environ_get environ_sizes_get proc_exit", "write": "fd_write",
    "clock_gettime": "clock_time_get", "clock_nanosleep": "poll_oneoff",
    "exit": "proc_exit", "_exit": "proc_exit",
    "putchar": "fd_write fd_close fd_fdstat_get fd_seek",
    "pthread_create": "sched_yield proc_exit", "pthread_detach": "sched_yield clock_time_get",
}


def clean(text):
    # Preserve line numbers, strings and raw assembly. Avoid interpreting examples
    # in comments as declarations.
    def replace(m):
        return '\n' * m[0].count('\n') + ' ' if m[0].startswith('/') else m[0]
    return re.sub(r'//[^\n]*|/\*.*?\*/|"(?:\\.|[^"\\\n])*"', replace, text, flags=re.S)


def lower(t):
    if t.startswith(("CPointer<", "CFunc<")) or t in (
            "Bool","UInt8","Int8","UInt16","Int16","Int32","UInt32","UIntNative","IntNative","ptr","i32"):
        return "i32"
    return {"Int64":"i64", "UInt64":"i64", "Unit":"", "nothing":"",
            "Float32":"f32", "Float64":"f64", "i64":"i64"}[t]


def csv(text):
    return tuple(t.strip() for t in text.split(",") if t.strip())


def cj_signature(m):
    # Callback types contain commas and nested parentheses. Only split before
    # the next named parameter. A CFunc itself occupies one table index.
    parts = re.split(r',\s*(?=\w+\s*:)', m["args"].strip()) if m["args"].strip() else []
    return tuple(lower(p.split(":",1)[1].strip()) for p in parts), lower(m["res"])


DECL = r'(?P<name>\w+)\s*\((?P<args>.*?)\)\s*:\s*(?P<res>\w+(?:<\w+>)?)'
EMIT = re.compile(r'\baddImportFunc\s*\(\s*"([^"]+)"\s*,\s*"([^"]+)"\s*,'
                  r'\s*\[([^\]]*)\]\s*,\s*\[([^\]]*)\]\s*\)')
ATTR = re.compile(r'AddFnStringAttr\((\w+),\s*"wasm-import-module",\s*attrValue:\s*'
                  r'(.+?)\)\s*AddFnStringAttr\(\1,\s*"wasm-import-name",\s*attrValue:\s*([^)]*)\)', re.S)
ASM = re.compile(r'\.import_module\s+(\w+),\s*"?([\w.:-]+)"?\s+'
                 r'\.import_name\s+\1,\s*"?([\w.:-]+)"?')
FUN = re.compile(r'\.functype\s+(\w+)\s*\(([^)]*)\)\s*->\s*\(([^)]*)\)')
WAT = re.compile(r'\(import\s+"([^"]+)"\s+"([^"]+)"\s+\(func(?:\s+\$[\w.-]+)?'
                 r'((?:\s*\((?:param|result)\s+[^()]+\))*)\s*\)\s*\)')


class Inventory:
    def __init__(self):
        self.guest = {}
        self.origins = defaultdict(list)
        self.foreign = {}
        self.link = {}
        self.routes = []
        self.files = 0

    def add(self, key, shape, source):
        check(self.guest.setdefault(key, shape) == shape, f"{source}: conflicting signatures for {key}")
        self.origins[key].append(source)

    def preview(self, names, source):
        for name in names.split():
            self.add(W+name, ABI[W+name], source)


def locate(path, text, m):
    return f"{path}:{text.count(chr(10), 0, m.start())+1}"


def assembly(inv, path, text, local):
    types = {}
    for m in FUN.finditer(text):
        name, args, result = m.groups()
        shape = (csv(args),result.strip())
        check(types.setdefault(name,shape) == shape, f"{path}: inconsistent .functype {name}")
        if re.search(r'(?m)^\s*'+re.escape(name)+r':\s*$',text):
            check(local.setdefault(name,shape) == shape, f"{path}: assembly definition drift {name}")
    matches = list(ASM.finditer(text))
    check(len(matches) == text.count(".import_name") == text.count(".import_module"),
          f"{path}: unsupported assembly import directive")
    for m in matches:
        symbol, module, field = m.groups()
        key = module+"."+field
        if symbol == "cjw_host_spawn":
            guard = text[:m.start()].rsplit("@When",1)[-1].split("]")[0]
            expected = SPAWN if 'asm_os == "js"' in guard else THREAD
            check('cjw_threads == "on"' in guard and 'asm_os' in guard and key == expected,
                  f"{path}: unexpected spawn target {key} under {guard}")
        inv.add(key, types[symbol], locate(path,text,m))


def runtime(inv, files):
    local = {}
    for path,text in files.items():
        assembly(inv,path,text,local)
    for path,text in files.items():
        decls = list(re.finditer(r'\bforeign\s+func\s+'+DECL,text,re.S))
        check(len(decls)==len(re.findall(r'\bforeign\s+func\b',text)),f"{path}: unparsed foreign func")
        for m in decls:
            name,shape,site = m["name"],cj_signature(m),locate(path,text,m)
            if name in local or name in LIBC:
                provider = "asm" if name in local else "libc"
                expected = local.get(name,LIBC.get(name))
                check(shape==expected, f"{site}: {name} {shape} != {provider} {expected}")
                inv.preview(LOWER.get(name,""), site+" "+name)
            else:
                # An unclassified declaration cannot silently disappear.
                key = re.sub(r'^(?:__imported_wasi_snapshot_preview1_|__wasi_|wasi_snapshot_preview1_)',W,name)
                if key == name:
                    key = W+name if W+name in ABI else name.replace("cj_", "cj.", 1)
                check(key.startswith((W,"cj.")),f"{site}: unclassified foreign func {name}")
                inv.add(key,shape,site)
                provider = key
            inv.foreign[site] = (name,shape,provider)
    names = {row[0] for row in inv.foreign.values()}
    check(not LIBC.keys()-names, f"lost libc declarations {sorted(LIBC.keys()-names)}")
    # wasm32-js links these over the wasi-libc preview1 layer, so libc is their only caller.
    names = names | {"__wasi_proc_exit", "__wasi_sched_yield", "__wasi_thread_spawn", "cjw_js_exit", "cjw_js_panic"}
    check(not local.keys()-names, f"unpaired runtime assembly exports {sorted(local.keys()-names)}")
    check({SPAWN,THREAD} <= inv.guest.keys(), "lost thread import branch")
    # crt1-command supplies argv. stdin and entropy are explicit SDK contracts,
    # even for a build in which no C reference pulls them in.
    inv.preview("args_get args_sizes_get", "wasi-libc crt1-command")
    inv.preview("fd_read random_get", "SDK command profile")
    return local


def emitter(inv,path,text):
    if path.name=="WasmBinary.cj":
        compact = re.sub(r'\s+', '', text)
        for fragment in ("WASM_I32:UInt8=0x7Fu8", "WASM_I64:UInt8=0x7Eu8",
                         "letty=internType(params,results)", "imports.add(WasmImportEntry(moduleName,fieldName,ty))",
                         "s.str(imp.moduleName)s.str(imp.fieldName)s.byte(0x00u8)s.u32(imp.typeIdx)"):
            check(fragment in compact,f"{path}: changed binary import encoding {fragment}")
    wat = list(WAT.finditer(text))
    check(len(wat)==len(re.findall(r'\(import\s+"',text)),f"{path}: unparsed WAT import")
    for m in wat:
        fields = re.findall(r'\((param|result)\s+([^)]+)\)',m[3])
        def values(kind):
            return tuple(t for k,types in fields if k==kind for t in types.split() if not t.startswith("$"))
        inv.add(m[1]+"."+m[2], (values("param"),",".join(values("result"))),locate(path,text,m))
    calls = list(EMIT.finditer(text))
    check(len(calls)==len(re.findall(r'(?<!func )\baddImportFunc\s*\(',text)), f"{path}: unparsed addImportFunc")
    for m in calls:
        mod,field,args,res = m.groups()
        def types(s):
            return tuple(t.removeprefix("WASM_").lower() for t in csv(s))
        inv.add(mod+"."+field, (types(args),",".join(types(res))), locate(path,text,m))
    attrs = list(ATTR.finditer(text))
    check(len(attrs)==text.count('"wasm-import-module"')==text.count('"wasm-import-name"'),
          f"{path}: unsupported wasm import attributes")
    for m in attrs:
        _,module,name = m.groups()
        site = locate(path,text,m)
        if re.fullmatch(r'"[^"]+"',module) and re.fullmatch(r'"[^"]+"',name):
            key = module[1:-1]+"."+name[1:-1]
            check(key in ABI,f"{site}: unclassified wasm import {key}")
            inv.add(key,ABI[key],site)
        else:
            check(re.sub(r'\s+','',module)=='if(binding.kind=="import"){"cangjie_js"}else{"env"}'
                  and name.strip()=="binding.symbol",f"{site}: unrecognized dynamic wasm import {module}.{name}")
            inv.routes.append(site)


def codegen(inv,src,rt,local):
    def resolve(name, shape, site):
        if name in LIBC or name=="llvm.trap":
            actual = LIBC.get(name,sig(0,""))
        elif name in local:
            actual = local[name]
        else:
            m = re.search(r'\bpublic\s+func\s+(?='+re.escape(name)+r'\s*\()'+DECL,rt,re.S)
            check(m, f"{site}: unresolved runtime target {name}")
            actual = cj_signature(m)
        check(actual==shape, f"{site}: runtime target {name} {shape} != {actual}")
        inv.link[name] = shape

    for path,text in src.items():
        calls = list(re.finditer(r'\bruntime\("([^"]+)",\s*(\w+),\s*\[([^\]]*)\]\)',text))
        check(len(calls)==text.count('runtime("'),f"{path}: unparsed runtime call")
        for m in calls:
            name,res,args = m.groups()
            resolve(name,(tuple(map(lower,csv(args))),lower(res)),locate(path,text,m))
        for m in re.finditer(r'GetOrInsertFunction\("(cjw_\w+)",\s*registerType\)',text):
            resolve(m[1],sig(2,""),locate(path,text,m))
        if '"cjw_handle_" + op' in text:
            for op in ("acquire","deref","release"):
                resolve("cjw_handle_"+op,sig(2,"" if op=="release" else "i32"),str(path))
    check(len(inv.routes)==2, "expected both ordinary and JSPI import routes")


def binding_inputs(inv,root):
    # Follow the concrete env-import producers behind binding.symbol. Other
    # imports use a per-program manifest and cannot be enumerated statically.
    surface = clean((root/SEMA/"InteropSurface.cj").read_text())
    members = clean((root/SEMA/"ForeignMembers.cj").read_text())
    check('handleImports.add(f, f.identifier.Val().replace("__cj_wasm_", "cjw_"))' in members
          and 'PendingBinding("env-import", f, symbol,' in surface, "host handle mapping drift")
    hooks = list(re.finditer(r'wasmForeignFunc\("(__cj_wasm_host_\w+)",\s*'
                             r'ArrayList<FuncParam>\(\[CreateFuncParam\("h", PrimitiveType\("(\w+)"\).*?\n'
                             r'\s*PrimitiveType\("(\w+)"\)', members))
    check(len(hooks)==2, "unrecognized host handle declarations")
    for m in hooks:
        inv.add("env."+m[1].replace("__cj_wasm_","cjw_"),((lower(m[2]),),lower(m[3])),
                locate(SEMA+"ForeignMembers.cj",members,m))
    releases = list(re.finditer(r'PendingBinding\("env-import", release, "(\w+)", "(\w+)", \["([^"]+)"\]',surface))
    check(len(releases)==1 and surface.count('PendingBinding("env-import"')==2, "env-import mapping drift")
    for m in releases:
        inv.add("env."+m[1],((lower(m[3]),),lower(m[2])),locate(SEMA+"InteropSurface.cj",surface,m))
    rows = re.findall(r'\["import",.*?,"([^"]+)",',surface)
    check(len(rows)==4 and set(rows)=={"cangjie_js"},f"unexpected provider namespaces {rows}")


def extract(root,rt_root):
    inv = Inventory()
    def sources(base,package,tests=False):
        for path in sorted((base/"packages"/package).rglob("*.cj")):
            if tests or not path.name.endswith("_test.cj"):
                inv.files += 1
                yield path.relative_to(base),path.read_text(encoding="utf-8")
    rt = {p:clean(s) for p,s in sources(rt_root,"rt_wasm",True)}
    local = runtime(inv,rt)
    relevant = {}
    for package in ("wasmemit","codegen"):
        for path,raw in sources(root,package):
            if path.name.startswith("Wasm") or re.search(
                    r'addImportFunc|WasmImportEntry|wasm-import-|\.import_(?:module|name)|wasi_snapshot_preview1|'
                    r'["\x27]cj["\x27]|__wasi_|"cjw_|\(import\s+"',raw):
                relevant[path] = clean(raw)
    for path in (ADAPTER,PLUGIN):
        relevant[Path(path)] = clean((root/path).read_text())
    for path,text in {**rt,**relevant}.items():
        emitter(inv,path,text)
        if path not in rt:
            assembly(inv,path,text,{})
        # Fail closed on new literal module references outside the known
        # templates, import calls and LLVM attributes.
        rest = WAT.sub('',ATTR.sub('',EMIT.sub('',ASM.sub('',text))))
        if str(path)==ADAPTER:
            rest = rest.replace("ns('cj')","",1)
            check("jsAdapterRuntime + jsAdapterImports + jsAdapterLoader" in text,
                  "generator no longer includes the parsed adapter")
        if str(path)==PLUGIN:
            rest = rest.replace("module !== 'wasi_snapshot_preview1'","",1)
            check(re.findall(r'\bforeign\s+func\s+(\w+)',text)==["sigaction"],
                  "review new native plugin declarations")
        check(not re.search(r'["\x27](?:wasi_snapshot_preview1|cj)["\x27]',rest),
              f"{path}: unclassified literal module reference")
        if path not in rt:
            check(not re.search(r'\b(?:__wasi_|__imported_wasi_|wasi_snapshot_preview1_)\w+',rest),
                  f"{path}: unclassified WASI symbol")
        check(rest.count("WasmImportEntry(")==int(path.name=="WasmBinary.cj"),
              f"{path}: unparsed binary import entry")
    codegen(inv,relevant,"\n".join(rt.values()),local)
    binding_inputs(inv,root)
    check({"cj.print","cj.panic",W+"poll_oneoff"} <= inv.guest.keys(),"lost required guest declarations")
    return inv
