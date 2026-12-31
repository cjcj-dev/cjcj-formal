"""Virtual file system: path normalisation over five symbolic segments, and file/directory exclusion."""
from engine import *
VF = lambda n: cj("basic/src/Vfs", n); N, JN = VF("VfsNormalize"), js("normalizePath")
K = [Int(f"seg{q}") for q in range(5)]; dom = [And(k >= 0, k < 6) for k in K]  # 0 empty, 1 '.', 2 '..', 3.. names
def lit(c): return re.sub(r"""(["'])(\.*)\1""", lambda m: str(len(m[2])), c.replace("===", "=="))
def walk(t, js_):
    """Returns the stack (length, slots), the lowest length seen, and whether the path was rejected."""
    skip = lit(cond(t, "seg === ''" if js_ else "seg.isEmpty()")); up = lit(cond(t, "seg === '..'" if js_ else 'seg == ".."'))
    pop = cond(t, "parts.length" if js_ else "parts.isEmpty") if js_ or "if (!parts.isEmpty())" in t else "(true)"
    d, low, rej, st = IntVal(0), IntVal(0), BoolVal(False), [IntVal(-1)] * 5
    for k in K:
        e = {"seg": k, "seg.isEmpty": lambda k=k: k == 0, "parts.isEmpty": lambda d=d: d == 0, "parts.length": If(d == 0, BoolVal(False), BoolVal(True))}
        sk, u_ = ev(skip, e), ev(up, e); g = ev(pop, e); add = And(Not(sk), Not(u_)); back = And(Not(sk), u_)
        if js_: rej = Or(rej, And(back, g)); back = And(back, Not(g))
        else: back = And(back, g)
        st = [If(And(add, d == q), k, If(And(back, d - 1 == q), -1, v)) for q, v in enumerate(st)]
        d = If(add, d + 1, If(back, d - 1, d)); low = If(d < low, d, low)
    return d, st, low, rej
prove(N, "vfs_root_clamped", "no sequence of five segments climbs above the virtual root", lambda t: walk(t, False)[2] < 0, ("if (!parts.isEmpty()) { parts.remove", "if (true) { parts.remove"), dom)
prove(N, "vfs_canonical_segments", "a normalised path contains no empty, '.' or '..' segment", lambda t: Or([And(v >= 0, v < 3) for v in walk(t, False)[1]]), ('seg == "."', 'seg == "..."'), dom)
def b(t):
    x, y = walk(t, True), walk(N.t, False); return And(Not(x[3]), Or(x[0] != y[0], *[p != q for p, q in zip(x[1], y[1])]))
prove(JN, "vfs_sdk_native_same_path", "every path the SDK accepts denotes the same file in the native VFS", b, ("seg === '.'", "seg === '...'"), dom)
F, D, root = Bools("is_file is_dir is_root")
e = {"vfsDirs.contains": lambda *_: D, "vfsFiles.contains": lambda *_: F, "p": root, "cur": 0}
prove(VF("VfsWriteFile"), "vfs_write_not_over_directory", "a write never makes one path both a file and a directory", lambda t: And(Not(ev(cond(t, "contains(p)"), e)), D), ("(vfsDirs.contains(p))", "(vfsFiles.contains(p))"))
prove(VF("VfsMakeDir"), "vfs_mkdir_not_over_file", "mkdir never turns an existing file into a directory", lambda t: And(Not(ev(cond(t, "contains(p)"), e)), F), ("(vfsFiles.contains(p))", "(vfsDirs.contains(p))"))
prove(VF("vfsEnsureDir"), "vfs_ancestor_not_file", "no ancestor that is a file is recorded as a directory", lambda t: And(ev(cond(t, "!vfsDirs"), e), Not(ev(cond(t, "contains(cur)", 1), e)), F), ("if (vfsFiles.contains(cur))", "if (vfsDirs.contains(cur))"))
prove(VF("VfsRemovePath"), "vfs_root_not_removable", "the root directory cannot be removed", lambda t: And(D, root, Not(ev(cond(t, "!vfsDirs").replace('p == "/"', "p"), e))), (' || p == "/"', ""))
c, l = Bools("ends_cj ends_ll")
def b(t): return ev(re.sub(r'p\.endsWith\("\.(\w+)"\)', r"\1", cond(t, "endsWith")), {"cj": c, "ll": l}) != Or(c, l)
prove(cj("browser/src/BrowserCompiler", "collectBrowserSources"), "vfs_stale_sources_removed", "all .cj and .ll files of a previous compile are removed under /work", b, ("||", "&&"))
