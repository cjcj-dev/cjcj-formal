# rt_loader dynamic library audit (Darwin Mach-O, Windows PE, ELF)

Runtime revision: `450f72d`. Run `python3 run_rt_loader_darwin_macho_pe.py`.
Nothing here was run on macOS or Windows; the results come from the models and
from reading the source.

## Proved

The bounds are two loader threads with three operations each, one
`FindCJSymbol` reader, one TypeInfo reader, one catalog entry, and all three
platforms. TLC and the Python BFS explore the same number of distinct states.
The main configuration assumes that the opened library does not resolve to a
host image (F1) and that the process is not exiting (F3). It leaves out
`OpenLibraryIndexed`, which the current code violates (F2).

Under those assumptions:

- On Mach-O, `dynMetadataHeader` returns the header that `__CJ_Init_Start`
  registered, so `LoadCJLibrary` never closes a valid library.
- No `FindCJSymbol` call, TypeInfo lookup or initializer runs on an unmapped
  image. Removing any one of the three waits breaks this (`_neg_symdrain`,
  `_neg_timdrain`, `_neg_initowner`).

The code before `450f72d` fails the first property: the raw cell has no slot,
`OnLoad` rejects it, and `dynamic_loader.cj:967` calls `dlclose` (`_neg_cell`,
`_neg_dlclose`).

**Host `Any`/`Object` TypeInfo is not safe in general.** The purge removes only
entries recorded for the header it is given, so unloading an unrelated library
leaves the host alone. In the main configuration that holds almost by
construction, because nothing there targets the host. `_find1_hostalias` is the
real test, and it fails (F1).

Not modelled: retained images (Android/OHOS), the symbol table, weak memory
ordering, and termination of the yield loops. `loaderLibraryOnLoad` is one step.

## Findings (non-blocking)

**[FIND] F1: Unloading a library can purge a live host image. High.**
`packages/rt_loader/src/dynamic_loader.cj:962-973, 1199-1205`

`LoadCJLibrary` binds whatever header the handle resolves to and records no
owner. `UnloadCJLibrary` then unregisters and purges that header even when
`dlclose` leaves the image mapped. Three ways to reach it:

- the name refers to an image already linked at startup;
- on ELF and Darwin, the library has no `_CJMetadataStart` of its own, and
  `dlsym(handle, ...)` finds the one in a Cangjie dependency;
- two basenames open the same image, and one of them is unloaded.

The host loses its image slot (PC lookup, stack maps, static roots) and its
`Any`/`Object` TypeInfo entries. Desktop ELF, macOS and Windows are exposed.
Android/OHOS images are RETAINED, which stops the unload path, but a failed
`InitCJLibrary` still purges at `:1049` without checking that flag.
Model: `_find1_hostalias`.

**[FIND] F2: A load racing an unload can lose its TypeInfo. Medium.**
`packages/rt_loader/src/dynamic_loader.cj:663-664` against `:963-964`

1. Thread A unloads and has run `loaderUnregisterImage`, but not the purge.
2. Thread B already passed the catalog check and holds its own `dlopen`
   reference. It sees no slot, so it registers and indexes the image again.
3. A's purge removes the entries B just added.
4. B binds. The slot exists, so nothing is indexed again.

`LoadCJLibrary` returns OK for a library with no TypeInfo, template or
extension entries. Making unregister and purge one step with respect to
`loaderLibraryOnLoad` fixes the model. Models: `_find2_reloadrace`,
`_find2_fixed`.

**[FIND] F3: An unload during process exit leaves pointers to unmapped memory. Medium.**
`packages/rt_loader/src/dynamic_loader.cj:630, 1200-1205`

After `loaderBeginProcessExit`, `loaderLibraryUnLoad` returns 0 and keeps the
metadata registered, but `UnloadCJLibrary` ignores that and still calls
`dlclose`. Another thread's PC or TypeInfo lookup can then read an unmapped
image. Skipping `dlclose` while exiting would avoid it. Model: `_find3_exit`.

**[FIND] F4: An invalid header loads "successfully" on Darwin and Windows. Low.**
`packages/rt_loader/src/dynamic_loader.cj:901, 963, 1064`

A bad magic or an unsupported version resolves to 0, the same value as "not a
Cangjie library". Load returns OK with nothing registered, and Init returns OK
because `hdr == 0` counts as success. ELF passes the raw symbol on, so the same
library is rejected there.

**[FIND] F5: Libraries are identified by basename only. Low.**
`packages/rt_loader/src/dynamic_loader.cj:937-950`

With `/a/libx.so` loaded, `LoadCJLibrary("/b/libx.so")` returns OK without
opening it.

**[FIND] F6: The Mach-O header check covers only the first and last byte. Low.**
`packages/rt_loader/src/macho_image.cj:500`

Two segments with a gap between them pass the check (Z3 gives a witness). Only
a malformed image can trigger it.

## Checked, no defect

- `TIM_OFF_ANY_TI` and `TIM_OFF_OBJ_TI` (`type_info_manager.cj:907-908`) are
  cleared and not repointed at another image. Nothing in `rt_loader` or
  `rt_api` reads them for lookup.
- `rtLoaderClose` sign-extends the `dlclose` result, so the all-ones test at
  `dynamic_loader.cj:1222` does see a failure of -1.
