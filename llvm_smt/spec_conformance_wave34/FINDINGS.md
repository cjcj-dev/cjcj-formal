# Wave 34 conformance findings

Two subtype decisions accept a package-local interface based on its spelling. Both witnesses use the unmodified compiler sources. They are separate from the 164 synthetic mutants. The positive proofs for `any_top` and `ctype_subtype` cover unshadowed built-ins. A passing suite also requires the two known discrepancies to remain reproducible until the baseline is reviewed.

All compiler paths are relative to `CJCJ_ROOT`. Specification references use `cangjie_spec/docs`.

## W34-01 · A local interface named Any inherits the built-in top-type treatment

**Source.** `packages/ast/src/Types.cj:610` in `Ty.IsAny` returns true for an interface whose short name is `Any`, before reaching the core declaration test at line 611. `packages/sema/src/TypeManager.cj:2063` in `TypeManager.IsSubtype` uses that answer on the boxed path and returns true at line 2065.

**Rule.** `Chapter_06_Classes.md:2533` grants top-type behavior to the built-in interface. `Chapter_11_Packages_and_Modules.md:433,579` describes the implicit core import and shadowing by local declarations. Under `Chapter_02_Types.md:3261–3304`, the unrelated `Int32` has no subtype path to the local interface in the example below.

**Z3 counterexample.** SAT with `kind_tag=2` (interface), `name_tag=1` (Any), `std_core=false`, `implements_marker=false`, `Int32_is_C_compatible=true`. The leaf is a concrete Int32, implicit boxing is enabled, neither type is a placeholder and the types are distinct. The compiler's fast path accepts the conversion. The required result is false.

**Recommended fix.** Preserve the dedicated built-in kind at line 608. For resolved interface types, use canonical core declaration identity or the existing `hasCoreInterfaceDecl` predicate instead of accepting a short name. Restrict any bootstrap fallback to known synthetic built-ins. Add the local interface and a true built-in assignment as regression cases.

## W34-02 · A local interface named CType admits C-compatible primitives

**Source.** `packages/ast/src/Types.cj:617` in `Ty.IsCType` succeeds on the short name before checking the declaration at line 618. `Ty.IsPrimitiveCType` includes Int32 at line 841 and `Ty.IsMetCType` uses it at line 863. `packages/sema/src/TypeManager.cj:2061–2065` in `TypeManager.IsSubtype` consequently admits the leaf through `ffiFastCheck`.

**Rule.** `Chapter_13_Interop.md:346,766` defines the C interop property of the built-in CType interface. The package shadowing rule above also applies to a locally declared CType. Int32 has no implementation of its required method.

**Z3 counterexample.** SAT with `kind_tag=2`, `name_tag=2` (CType), `std_core=false`, `implements_marker=false`, `Int32_is_C_compatible=true`. With distinct concrete types and no other fast path, `ffiFastCheck=true` while the specified subtype result is false.

**Recommended fix.** Resolve CType by the core interface declaration before applying the interop shortcut. Test both a C-compatible primitive and a non-C-compatible type against the local namesake.

## Reproduction

`python3 counterexamples.py` prints the two satisfying assignments. Tags are model-local labels. Both source paths are feasible because `TypeManager.GetInterfaceTy` uses `declName` at `packages/sema/src/TypeManager.cj:1350`, which takes the identifier at line 4635. `InterfaceTy.init` stores the short name and the declaration separately at `packages/ast/src/Types.cj:1548–1550`.

```cangjie
package probe
interface Any {
    func marker(): Int32
}
func asLocal(x: Int32): Any { x }
func useLocal(a: Any): Int32 { a.marker() }
main() {}
```
