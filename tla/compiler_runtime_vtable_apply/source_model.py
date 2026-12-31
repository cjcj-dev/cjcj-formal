"""Extracts the constants and tables the proofs use from the live source trees.

Every lookup is strict: a missing pattern raises SourceDrift, which the runner
reports as a failure. Nothing here falls back to a hard-coded value.
"""
import re
from pathlib import Path

APPLY = "packages/rt_api/src/rt_apply.cj"
TYPE_INFO = "packages/rt_loader/src/type_info.cj"
TIM = "packages/rt_loader/src/type_info_manager.cj"
OBJ_HEADER = "packages/rt_obj/object_header.cj"
OBJ_MODEL = "packages/rt_loader/src/object_model.cj"
ASM = "packages/rt_asm/src/asm/"
LAYOUT = "packages/codegen/src/RuntimeLayout.cj"
CGCOMMON = "packages/codegen/src/CGCommonDef.cj"
IED = "packages/codegen/src/InterfaceExtensionDef.cj"


class SourceDrift(Exception):
    pass


class Tree:
    def __init__(self, root):
        self.root = Path(root)
        self.cache = {}

    def text(self, rel):
        if rel not in self.cache:
            path = self.root / rel
            if not path.is_file():
                raise SourceDrift(f"missing source file {path}")
            self.cache[rel] = path.read_text(encoding="utf-8", errors="replace")
        return self.cache[rel]

    def need(self, rel, pattern, flags=0):
        m = re.search(pattern, self.text(rel), flags)
        if not m:
            raise SourceDrift(f"{rel}: no match for /{pattern}/")
        return m

    def has(self, rel, literal):
        return literal in self.text(rel)

    def line(self, rel, literal, nth=0):
        pos = -1
        for _ in range(nth + 1):
            pos = self.text(rel).find(literal, pos + 1)
            if pos < 0:
                raise SourceDrift(f"{rel}: no occurrence of {literal!r}")
        return self.text(rel).count("\n", 0, pos) + 1


def number(text):
    text = re.sub(r"(?:[ui](?:8|16|32|64))$", "", text.strip()).replace("_", "")
    return int(text, 0)


def const(tree, rel, name):
    m = tree.need(rel, rf"^\s*(?:public\s+)?const {name}\s*:\s*\w+\s*=\s*([0-9][0-9A-Za-z_]*)", re.M)
    return number(m.group(1))


def when_holds(cond, arch, os_name):
    env = {"arch": arch, "os": os_name}
    for part in cond.split("&&"):
        m = re.fullmatch(r'\s*(arch|os)\s*(==|!=)\s*"(\w+)"\s*', part)
        if not m:
            raise SourceDrift(f"unsupported @When condition {cond!r}")
        if (env[m.group(1)] == m.group(3)) != (m.group(2) == "=="):
            return False
    return True


def when_const(tree, rel, name, arch, os_name):
    found = re.findall(rf"@When\[([^\]]+)\]\s*\nconst {name}\s*:\s*\w+\s*=\s*(\w+)", tree.text(rel))
    values = [v for cond, v in found if when_holds(cond, arch, os_name)]
    if len(values) != 1:
        raise SourceDrift(f"{rel}: {name} has {len(values)} active definitions on {arch}/{os_name}")
    return values[0] == "true" if values[0] in ("true", "false") else number(values[0])


X86_GPR = {"sysv": ["rdi", "rsi", "rdx", "rcx", "r8", "r9"], "win64": ["rcx", "rdx", "r8", "r9"]}


def stub_segments(tree, rel):
    text = re.sub(r"//[^\n]*", "", tree.text(rel))
    m = re.search(r"^\s*\.?L_apply_copy_args:(.*?)^\s*\.?L_apply_copy_(?:args_)?end:(.*?)^\s*(?:callq?|blr)\s",
                  text, re.S | re.M)
    if not m:
        raise SourceDrift(f"{rel}: apply stub copy loop not found")
    return text[max(0, m.start() - 700):m.start()], m.group(1), m.group(2)


def x86_stub(tree, rel, abi):
    before, loop, after = stub_segments(tree, rel)
    bases = {int(x) for x in re.findall(r"(?:addq\s+\$|leaq\s+)(\d+)(?:,\s*%r(?!sp\b)|\(%r(?!sp\b))", before)}
    if len(bases) != 1 or not re.search(r"subq\s+\$8,", loop) or "pushq" not in loop:
        raise SourceDrift(f"{rel}: unexpected spill copy {sorted(bases)}")
    off, gpr, fpr, shadow = {}, {}, {}, 0
    for line in after.splitlines():
        if m := re.search(r"addq\s+\$(\d+),\s*%(\w+)", line):
            off[m.group(2)] = off.get(m.group(2), 0) + int(m.group(1))
        elif re.search(r"\bpushq\b", line):
            shadow += 8
        elif m := re.search(r"subq\s+\$(\d+),\s*%rsp", line):
            shadow += int(m.group(1))
        elif m := re.search(r"ReloadAt\s+(-?\d+),\s*(-?\d+),\s*(\w+),\s*(.+)", line):
            slot = off.get(m.group(3), 0) + int(m.group(1))
            step = int(m.group(2))
            for r in (x.strip() for x in m.group(4).split(",") if x.strip()):
                if r in X86_GPR[abi]:
                    gpr[X86_GPR[abi].index(r)] = slot
                slot += step
        elif m := re.search(r"ReloadXMM\s+(\d+),\s*(\d+),\s*(-?\d+),\s*(-?\d+),\s*(\w+)", line):
            lo, hi, base_off, step, base_reg = int(m.group(1)), int(m.group(2)), int(m.group(3)), int(m.group(4)), m.group(5)
            for n in range(lo, hi + 1):
                fpr[n] = off.get(base_reg, 0) + base_off + step * (n - lo)
        elif m := re.search(r"mov\w+\s+(\d*)\(%(\w+)\),\s*%(\w+)", line):
            at, dst = off.get(m.group(2), 0) + int(m.group(1) or 0), m.group(3)
            if dst in X86_GPR[abi]:
                gpr[X86_GPR[abi].index(dst)] = at
            elif dst.startswith("xmm"):
                fpr[int(dst[3:])] = at
    return dict(base=bases.pop(), gpr=gpr, fpr=fpr, shadow=shadow, x8=False)


def arm_stub(tree, rel):
    before, _, after = stub_segments(tree, rel)
    bases = {int(x) for x in re.findall(r"add\s+x[01],\s*x\d+,\s*#(\d+)", before)}
    if len(bases) != 1:
        raise SourceDrift(f"{rel}: unexpected spill base {sorted(bases)}")
    off, regs = {}, {"x": {}, "d": {}}
    for line in after.splitlines():
        if m := re.search(r"add\s+x(\d+),\s*x\1,\s*#(\d+)", line):
            off[m.group(1)] = off.get(m.group(1), 0) + int(m.group(2))
        elif m := re.search(r"ldp\s+([xd])(\d+),\s*[xd](\d+),\s*\[x(\d+)(?:,\s*#(\d+))?\](?:,\s*#(\d+))?", line):
            bank, a, b, src, disp, post = m.groups()
            at = off.get(src, 0) + int(disp or 0)
            regs[bank][int(a)], regs[bank][int(b)] = at, at + 8
            off[src] = off.get(src, 0) + int(post or 0)
    return dict(base=bases.pop(), gpr=regs["x"], fpr=regs["d"], shadow=0,
                x8=bool(re.search(r"mov\s+x8,\s*x4", before)))


TARGETS = [
    ("x86_64-linux", "x86_64", "Linux", "sysv", "rt_stubs_x86_64.cj"),
    ("x86_64-darwin", "x86_64", "macOS", "sysv", "rt_stubs_x86_64.cj"),
    ("x86_64-windows", "x86_64", "Windows", "win64", "x86_64_win.cj"),
    ("aarch64-linux", "aarch64", "Linux", "aapcs64", "rt_stubs_aarch64.cj"),
    ("aarch64-darwin", "aarch64", "macOS", "aapcs64", "rt_stubs_aarch64.cj"),
]

TI_FIELDS = [  # compiler name, rt_loader name, rt_obj name, byte width
    ("typeInfoName", "NAME", "NAME", 8), ("type", "TYPE", "TYPE", 1), ("flag", "FLAG", "FLAG", 1),
    ("fieldNum", "FIELD_NUM", "FIELD_NUM", 2), ("instanceSize", "INSTANCE_SIZE", "INSTANCE_SIZE", 4),
    ("gctib", "GCTIB", "GCTIB", 8), ("uuid", "UUID", "UUID", 4), ("align", "ALIGN", "ALIGN", 1),
    ("typeArgsNum", "TYPE_ARGS_NUM", "TYPE_ARGS_NUM", 1),
    ("validInheritNum", "VALID_INHERIT_NUM", "VALID_INHERIT_NUM", 2),
    ("fieldOffsets", "FIELD_OFFSETS", "FIELD_OFFSETS", 8), ("sourceGeneric", "SOURCE_GENERIC", "SOURCE_GENERIC", 8),
    ("typeArgs", "TYPE_ARGS", "TYPE_ARGS", 8), ("fields", "FIELDS", "FIELDS", 8),
    ("superTypeInfo", "SUPER", "SUPER", 8), ("vExtensionDataStart", "VEXT", "VEXTENSION_START", 8),
    ("mTableDesc", "MTABLE_DESC", "MTABLE_DESC", 8), ("reflectInfo", "REFLECT", "REFLECT_INFO", 8),
]

ED_ROLES = [  # LLVM struct index, runtime reader constant, emitter expression for that index
    (0, "ARG_NUM", r"defConstants\.add\(unsafe \{\s*LLVMConstInt\(i32Type,\s*if \([^\n]*IsDynamicGI\(\)\)"),
    (1, "INTERFACE_TYPE_INFO_FLAG", r"content\[1\] = unsafe \{\s*LLVMConstInt\([^\n]*if \(iFn\[1\]\)"),
    (2, "FLAG", r"content\[2\] = unsafe \{\s*LLVMConstInt\([^\n]*\n\s*ExtensionDefFlag\("),
    (3, "FUNC_TABLE_SIZE", r"content\[3\] = unsafe \{\s*LLVMConstInt\([^\n]*UInt64\(funcTableSize\)"),
    (4, "TARGET", r"(?:defConstants\.add\(unsafe[^\n]*\n\s*){3}defConstants\.add\(GetTargetType\("),
    (5, "INTERFACE_TYPE_INFO", r"content\[5\] = iFn\[0\]"),
    (6, "WHERE_COND_FN", r"content\[6\] = GenerateWhereConditionFn\(\)"),
    (7, "FUNC_TABLE", r"content\[7\] = GenerateFuncTableForType\("),
]


def load(rt_root, cjcj_root):
    rt, cj = Tree(rt_root), Tree(cjcj_root)
    m = {"rt": rt, "cj": cj, "targets": []}
    buf = const(rt, APPLY, "APPLY_BUF_WORDS")
    guards = {int(x) for x in re.findall(r"if \(sIdx >= APPLY_BUF_WORDS - (\d+)u64\) \{ return false \}", rt.text(APPLY))}
    if len(guards) != 1:
        raise SourceDrift(f"{APPLY}: spill guards {sorted(guards)}")
    rt.need(APPLY, r"const APPLY_REG_SLOTS: UInt64 = APPLY_GPRS \+ APPLY_FPRS")
    margin = guards.pop()
    for name, arch, os_name, abi, stub in TARGETS:
        s = x86_stub(rt, ASM + stub, abi) if arch == "x86_64" else arm_stub(rt, ASM + stub)
        g = when_const(rt, APPLY, "APPLY_GPRS", arch, os_name)
        f = when_const(rt, APPLY, "APPLY_FPRS", arch, os_name)
        if sorted(s["gpr"]) != list(range(g)) or sorted(s["fpr"]) != list(range(f)):
            raise SourceDrift(f"{stub}: reloads {sorted(s['gpr'])}/{sorted(s['fpr'])}, expected {g}/{f}")
        m["targets"].append(dict(name=name, abi=abi, G=g, F=f, buf=buf, margin=margin, stub=s,
                                 x8=when_const(rt, APPLY, "APPLY_SRET_IN_X8", arch, os_name),
                                 shared=when_const(rt, APPLY, "APPLY_SHARED_REG_IDX", arch, os_name)))

    m["ti"] = []
    for comp, loader, obj, width in TI_FIELDS:
        c = number(cj.need(LAYOUT, rf"static let {comp}Offset: UInt64 = (\w+)").group(1))
        m["ti"].append((comp, c, const(rt, TYPE_INFO, "TI_OFF_" + loader),
                        const(rt, OBJ_HEADER, f"TI64_{obj}_OFFSET"), width))
    m["ti_size"] = (number(cj.need(LAYOUT, r"static let TypeInfoSize: UInt64 = (\w+)").group(1)),
                    const(rt, OBJ_HEADER, "TI64_TOTAL_SIZE"))
    m["ti_count"] = number(cj.need(LAYOUT, r"static let FieldCount: Int64 = (\w+)").group(1))

    body = cj.need(CGCOMMON, r"func GetOrCreateExtensionDefType\(.*?SetStructTypeBody\(result, body\)", re.S).group(0)
    size = {"i8Ty": 1, "i16Ty": 2, "i32Ty": 4, "i8PtrTy": 8}
    m["ed_types"] = [size[t] for t in re.findall(r"body\.add\((\w+)\)", body)]
    if len(m["ed_types"]) != len(ED_ROLES):
        raise SourceDrift(f"{CGCOMMON}: ExtensionDef has {len(m['ed_types'])} fields")
    m["ed"] = []
    for idx, role, emitter in ED_ROLES:
        cj.need(IED, emitter)
        m["ed"].append((idx, role, const(rt, TYPE_INFO, "ED_OFF_" + role)))

    flag = cj.need(IED, r"func ExtensionDefFlag\(.*?return flag", re.S).group(0)
    fm = re.search(r"var flag: UInt64 = (\w+).*?if \(direct\) \{\s*flag \|= (\w+).*?"
                   r"IsSameRootPackage\(.*?flag \|= (\w+)", flag, re.S)
    if not fm:
        raise SourceDrift(f"{IED}: ExtensionDefFlag shape changed")
    m["ed_flag"] = tuple(number(x) for x in fm.groups())
    m["rt_flag"] = dict(outer=const(rt, TYPE_INFO, "ED_FLAG_OUTER_TI_FAST_PATH"), direct=const(rt, TIM, "ED_FLAG_DIRECT"),
                        lock=const(rt, TIM, "ED_FLAG_LOCK_BIT"), updated=const(rt, TIM, "ED_FLAG_UPDATED_BITS"))
    m["sret"] = dict(bits=[const(rt, APPLY, f"MODIFIER_HAS_SRET{i}") for i in range(4)],
                     mask=const(rt, APPLY, "MODIFIER_SRET_MASK"), mut=const(rt, APPLY, "MODIFIER_MUT"))
    # Function table: fn pointers first, then the outer TypeInfo entries.
    cj.need(IED, r"values\.add\(all: outerTypes\)")
    rt.need(TIM, r"rawReadU64\(ft \+ ftSize \* 8u64 \+ index \* 8u64\)")
    m["emit_fn_for_args"] = bool(re.search(
        r"if \(targetType\.GetTypeArgs\(\)\.isEmpty\(\)\) \{\s*GenerateOuterTi\(method, parent\)\s*\} else \{"
        r"\s*GenerateOuterTiFn\(method, parent\)", cj.text(IED)))
    m["read_raw_on_argnum0"] = bool(re.search(
        r"if \(rawReadU32\(ed \+ ED_OFF_ARG_NUM\) == 0u32\) \{\s*return entry\s*\}", rt.text(TIM)))
    return m
