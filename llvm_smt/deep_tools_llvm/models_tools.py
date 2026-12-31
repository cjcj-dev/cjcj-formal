"""cjcj-tools verification conditions. Each entry names the production symbol, the
source fragments cut from its body, the independently stated property, and the
mutation applied to the *extracted* source text."""
from z3 import And, Implies, Not, Or, ULE, ZeroExt
from vc import after, arms, at

MODELS = []


def M(mid, file, sym, parts, spec, mut, note, **kw):
    MODELS.append(dict(id=mid, repo="cjcj-tools", file="packages/" + file, sym=sym,
                       parts=parts, spec=spec, mut=mut, note=note, **kw))


def rng(x, *names, hi=1 << 40):
    return And([And(x.v(n) >= 0, x.v(n) <= hi) for n in names])


def byte(x, *names):
    return rng(x, *names, hi=255)


# ---------------------------------------------------------------- lsp
M("lsp_resync_header_bounds", "lsp/protocol/src/Framing.cj", "MessageFramer.findResyncHeaderStart",
  lambda b: dict(outer=after(b, 'while ('), crlf=after(b, "&& pending[j] <= 57) { j++ }\nlet digitCount = j - digitsStart\nif (digitCount >= 1 && digitCount <= 18) {\nwhile (j < total && (pending[j] == 32 || pending[j] == 9)) { j++ }\nif ("), digits=at(b, "if (digitCount", "digitCount")),
  lambda E, x: (rng(x, "i", "j", "k", "prefixLen", "total"),
                And(Implies(And(E.b("outer"), x.v("k") < x.v("prefixLen")), x.v("i") + x.v("k") < x.v("total")),
                    Implies(E.b("crlf"), x.v("j") + 1 < x.v("total")),
                    Implies(E.b("digits"), And(x.v("digitCount") > 0, x.v("digitCount") <= 18)))),
  ("crlf", "j + 1 < total", "j + 1 <= total"),
  "accepted Content-Length header reads stay inside pending and length fits Int64")

M("lsp_file_uri_escape", "lsp/server/src/main.cj", "fileUri",
  lambda b: dict(raw=after(b, "let byte = bytes[i]\nif ("), hi=after(b, "digits[Int64("), lo=after(b, "digits[Int64(byte / 16)], digits[Int64(")),
  lambda E, x: (And(byte(x, "byte"), rng(x, "i", "bytes.size")),
                And(E.i("hi") >= 0, E.i("hi") < 16, E.i("lo") >= 0, E.i("lo") < 16,
                    E.i("hi") * 16 + E.i("lo") == x.v("byte"),
                    Implies(E.b("raw"), And(x.v("byte") != 37, x.v("byte") < 128, x.v("byte") > 32,
                                            Implies(x.v("byte") == 58, And(x.v("i") == 2, x.v("bytes.size") > 3)))))),
  ("hi", "byte / 16", "byte / 8"), "percent escape is an invertible nibble pair and '%' is never emitted raw")

M("lsp_retained_option_abi", "lsp/server/src/Project.cj", "retainedSemanticOption",
  lambda b: dict(ret=after(b, "return ")),
  lambda E, x: (True, And([E.on("ret", "id", x.c(k)) for k in
                ("ID.TARGET", "ID.SYSROOT", "ID.RUNTIME_ABI", "ID.FREESTANDING", "ID.CONDITIONAL_COMPILATION_CONFIG",
                 "ID.PLUGIN_PATH", "ID.WASM_WIT")] + [Not(E.on("ret", "id", x.c("ID.OUTPUT")))])),
  ("ret", "ID.SYSROOT", "ID.OUTPUT"), "every semantic-identity option survives into the LSP compile")

M("lsp_receiver_static_access", "lsp/src/Completion.cj", "CompletionIndex.receiver",
  lambda b: dict(st=after(b, "let staticAccess = "), skip=after(b, "GetAccessibleDecls(tm, ctx, site, candidates)) {\nif (")),
  lambda E, x: (x.b("staticAccess") == E.b("st"),
                And(Implies(Not(E.b("skip")), And(x.b("decl.TestAttr(Attribute.STATIC)") == x.b("staticAccess"),
                    x.b("visible(doc, decl)"), Not(x.b("decl.TestAttr(Attribute.CONSTRUCTOR)")))),
                    Implies(x.b("instance"), Not(E.b("st"))))),
  ("skip", "|| !visible(doc, decl)", "&& !visible(doc, decl)"),
  "offered members are visible, non-constructor and match static/instance access", bools=["staticAccess"])

M("lsp_rename_version_fence", "lsp/server/src/Rename.cj", "RenameTransaction.result",
  lambda b: dict(stale=after(b, "versions[snapshot.uri] = snapshot.version\nif ("), disk=after(b, "for ((path, snapshot) in sources) {\nif (")),
  lambda E, x: (True, And(Implies(And(Not(E.b("stale")), x.b("sources.contains(snapshot.uri)")),
                And(x.v("sources[snapshot.uri].version") == x.v("snapshot.version"),
                    x.v("sources[snapshot.uri].text") == x.v("snapshot.text"))),
                Implies(And(Not(E.b("disk")), Not(x.b("versions.contains(path)"))),
                        x.v("String.fromUtf8(File.readFrom(path))") == x.v("snapshot.text")))),
  ("stale", "|| sources[snapshot.uri].text", "&& sources[snapshot.uri].text"),
  "rename edits are emitted only against an unchanged version+text snapshot")

M("lsp_rename_allowed_filter", "lsp/src/Semantics.cj", "SemanticDocument.renameAllowed",
  lambda b: dict(rej=after(b, "if ("), kind=at(b, "return (decl as VarDecl)", "(decl as VarDecl)")),
  lambda E, x: (True, And(Implies(Not(E.b("rej")), And(Not(x.b("decl.isInMacroCall")), Not(x.b("decl.curMacroCall.isSome()")),
                Not(x.b("index.unsupportedImports.contains(decl)")),
                Not(x.b("decl.TestAnyAttr(Attribute.OVERRIDE, Attribute.OPEN, Attribute.ABSTRACT)")))),
                Implies(x.b("(decl as FuncDecl).isSome()"), E.b("kind")))),
  ("rej", "decl.isInMacroCall ||", "decl.isInMacroCall &&"),
  "macro-owned, imported and virtual declarations are never renameable")

M("lsp_completion_recovered_range", "lsp/src/Semantics.cj", "SemanticDocument.CheckCompletion",
  lambda b: dict(rec=after(b, "index.recovered.get(snapshot.uri)) {\n"), fatal=after(b, "{ record.start }\nif (")),
  lambda E, x: (True, And(E.b("rec") == And(x.v("start") == x.v("first"), x.v("end") == x.v("last")),
                Implies(Not(E.b("fatal")), And(x.v("begin.fileID") != 0,
                        x.v("record.diagCategory") != x.c("DiagCategory.IMPORT_PACKAGE"),
                        x.v("record.diagCategory") != x.c("DiagCategory.MODULE"))))),
  ("rec", "start == first && end == last", "start == first || end == last"),
  "parser recovery is honoured only for the exact edited range")

M("lsp_completion_stale_slice", "lsp/server/src/Completion.cj", "CompletionRequest.result",
  lambda b: dict(bad=after(b, 'if (before.endsWith(".")) {\nif ('), org=after(b, "if (organization) { path[.."), dot=after(b, 'path.endsWith(".")) { path[..')),
  lambda E, x: (And(rng(x, "at", "doc.snapshot.text.size", "path.size"),
                    Implies(x.b('path.endsWith("::")'), x.v("path.size") >= 2),
                    Implies(x.b('path.endsWith(".")'), x.v("path.size") >= 1)),
                And(Implies(Not(E.b("bad")), And(x.v("at") <= x.v("doc.snapshot.text.size"), x.b('doc.snapshot.text[0..at].endsWith(".")'))),
                    Implies(x.b('path.endsWith("::")'), And(E.i("org") >= 0, E.i("org") == x.v("path.size") - 2)),
                    Implies(x.b('path.endsWith(".")'), E.i("dot") >= 0))),
  ("bad", "at > doc.snapshot.text.size ||", "at > doc.snapshot.text.size &&"),
  "stale-snapshot offset is range-checked before the text slice is used")

M("lsp_command_metadata_slices", "lsp/server/src/Project.cj", "ProjectCommand.readCommandMetadata",
  lambda b: dict(mod=after(b, '{ break }\nif ('), tgt=after(b, '[14..] }\nelse if ('),
                 ms=after(b, 'startsWith("--module-name=")) { mod = arguments[i]['),
                 ts=after(b, 'startsWith("--target=")) { tgt = arguments[i][')),
  lambda E, x: (rng(x, "i", "arguments.size"),
                And(Implies(E.b("mod"), x.v("i") + 1 < x.v("arguments.size")), Implies(E.b("tgt"), x.v("i") + 1 < x.v("arguments.size")),
                    E.i("ms") == len("--module-name="), E.i("ts") == len("--target="))),
  ("tgt", "i + 1 < arguments.size", "i + 1 <= arguments.size"),
  "option values are read in bounds and '=' forms skip exactly the option prefix")

# ---------------------------------------------------------------- cjpm
M("cjpm_toml_unicode_escape_cursor", "cjpm/src/toml/parser.cj", "Parser.replaceEscapes",
  lambda b: dict(u=after(b, "case 'u' =>\nlet escaped = asciiEscapeToUnicode(it, s[r + 1.."), au=after(b, "s[r + 1..r + 5])\nreplaced.add(escaped)\nr += "),
                 U=after(b, "case 'U' =>\nlet escaped = asciiEscapeToUnicode(it, s[r + 1.."), aU=after(b, "s[r + 1..r + 9])\nreplaced.add(escaped)\nr += "),
                 end=after(b, "r += 1\nif (")),
  lambda E, x: (rng(x, "r", "s.size"),
                And(E.i("u") - x.v("r") - 1 == 4, x.v("r") + E.i("au") == E.i("u"), E.i("U") - x.v("r") - 1 == 8,
                    x.v("r") + E.i("aU") == E.i("U"), Implies(Not(E.b("end")), x.v("r") < x.v("s.size")))),
  ("aU", "9", "8"), "\\u/\\U consume exactly 4/8 hex digits and leave the cursor after them")

M("cjpm_toml_signed_number_start", "cjpm/src/toml/lex_state.cj", "LexStateMachine.lexDecimalNumberStart",
  lambda b: dict(base=arms(b, "p", 'return lex.errorf(\ntr("cannot use sign'), inf=after(b, "case r'i' =>\nif ("), nan=after(b, "case r'n' =>\nif (")),
  lambda E, x: (True, And(E.b("base") == Or([x.v("p") == ord(c) for c in "box"]),
                Not(E.b("inf")) == And(x.b("lex.accept(r'n')"), x.b("lex.accept(r'f')")),
                Not(E.b("nan")) == And(x.b("lex.accept(r'a')"), x.b("lex.accept(r'n')")))),
  ("inf", "||", "&&"), "signed inf/nan need the full spelling; signed 0b/0o/0x is rejected")

M("cjpm_executable_name_grammar", "cjpm/src/config/verify.cj", "isExecutableNamePart",
  lambda b: dict(letter=after(b, "for (byte in part) {\nif ("), digit=after(b, "return false\n} else if ("), bad=at(b, "} else if (!isOutput", "!isOutput")),
  lambda E, x: (byte(x, "byte"),
                And(E.b("letter") == Or(And(x.v("byte") >= 97, x.v("byte") <= 122), And(x.v("byte") >= 65, x.v("byte") <= 90)),
                    Implies(And(Not(E.b("letter")), Not(E.b("digit")), Not(E.b("bad"))),
                            And(x.b("isOutput"), Or(x.v("byte") == 45, x.v("byte") == 46))))),
  ("bad", "!isOutput ||", "!isOutput &&"), "path/shell metacharacters never pass the executable-name filter")

M("cjpm_each_args_quote_parity", "cjpm/src/config/common_util.cj", "parseEachArgs",
  lambda b: dict(split=after(b, "if (k == r'=') {\nif ("), empty=after(b, "res.add(option)\n} else if ("), unbal=at(b, "if (counts % 2 != 0", "counts % 2 != 0")),
  lambda E, x: (rng(x, "counts", "equals"),
                And(Not(And(E.b("empty"), E.b("unbal"))), Implies(E.b("split"), And(Not(E.b("unbal")), x.v("equals") == 0,
                    Not(x.b("option.isEmpty()")))))),
  ("empty", "counts % 2 == 0", "counts % 2 != 0"), "explicit empty argument and unbalanced-quote fallback are exclusive")

M("cjpm_match_option_bounds", "cjpm/src/command/common.cj", "matchOption",
  lambda b: dict(none=at(b, 'if (!arg.startsWith("-")', '!arg.startsWith("-")'),
                 tv=at(b, "let takesValue = offset", "offset"),
                 rej=at(b, "if (arg.size > 2", "arg.size > 2")),
  lambda E, x: (rng(x, "arg.size", "offset", "shortArg.size"),
                And(Implies(Not(E.b("none")), x.v("arg.size") >= 2),
                    Implies(E.b("tv"), x.v("offset") + 1 < x.v("shortArg.size")),
                    Implies(And(x.v("arg.size") > 2, Not(E.b("rej"))), x.b("takesValue")))),
  ("tv", "offset + 1 < shortArg.size", "offset + 1 <= shortArg.size"),
  "short-option lookahead stays in bounds and suffixes need a value-taking option")

M("cjpm_require_range_pairing", "cjpm/src/config/dep_version.cj", "RequireVersion.init",
  lambda b: dict(add=at(b, "if (valid", "valid"), two=after(b, "ranges.add(RequireRange(floor, ceil))\n}\nindex += "), loop=after(b, "while (")),
  lambda E, x: (And(rng(x, "index", "brokenRequireArr.size"), x.v("index") + 1 < x.v("brokenRequireArr.size")),
                And(E.b("loop"), Implies(E.b("add"), And(x.b("valid"), x.v("floor") <= x.v("ceil"))),
                    E.i("two") == 2, x.v("index") + E.i("two") <= x.v("brokenRequireArr.size"))),
  ("add", "valid && floor", "valid || floor"), "only non-empty closed intervals are added; range consumes its two halves")

M("cjpm_decl_modifier_set", "cjpm/src/implement/map.cj", "isDeclModifier",
  lambda b: dict(ret=after(b, "return ")),
  lambda E, x: (Not(x.b("isVisibilityKeyword(text)")),
                And([E.on("ret", "text", x.c(f'"{k}"')) for k in ("open", "abstract", "sealed", "static", "foreign", "unsafe", "mut", "override", "redef", "operator")] +
                    [Not(E.on("ret", "text", x.c(f'"{k}"'))) for k in ("func", "class", "struct", "enum", "interface", "let", "var", "import", "package")])),
  ("ret", '"mut"', '"let"'), "all modifiers are skipped and no declaration introducer is swallowed")

M("cjpm_wasm_asset_containment", "cjpm/src/config/target.cj", "normalizeWasmJsAssets",
  lambda b: dict(bad=after(b, "let badTraversal = "), miss=after(b, '""\n}\nif (') , esc=at(b, "if (!canonical", "!canonical")),
  lambda E, x: (True, Implies(And(Not(E.b("bad")), Not(E.b("miss")), Not(E.b("esc"))),
                And(x.b("canonical.startsWith(rootPrefix)"), Not(x.b("Path(asset).isAbsolute()")), x.b("fileExists(canonical)"),
                    Not(x.b('asset.split("/", removeEmpty: false).contains("..")'))))),
  ("bad", "asset.isEmpty() || Path(asset).isAbsolute()", "asset.isEmpty() && Path(asset).isAbsolute()"),
  "accepted JS assets exist and stay under the canonical package root")

M("cjpm_history_resolve_defaults", "cjpm/src/config/history.cj", "deserializeResolve",
  lambda b: {k: after(b, f'dms.get("{k}") as DataModelBool) ?? DataModelBool(') for k in ("isMacroPackage", "hasProdFiles", "hasTestFiles", "hasTestsInProdFiles")} |
            dict(acc=after(b, 'dms.get("accessLevel") as DataModelString) ?? DataModelString(')),
  lambda E, x: (True, And(*[Not(E.b(k)) for k in ("isMacroPackage", "hasProdFiles", "hasTestFiles", "hasTestsInProdFiles")],
                          E.i("acc") == x.c('"public"'))),
  ("hasTestFiles", "false", "true"), "fields absent from an old cache decode to conservative defaults")

M("cjpm_command_flag_scan", "cjpm/src/implement/build.cj", "appendCommandOptions",
  lambda b: dict(step=at(b, "flagIdx += if", "if", True), th=at(b, "if (compileTask.wasmThreads", "compileTask.wasmThreads")),
  lambda E, x: (And(rng(x, "flagIdx", "effectiveFlags.size"), x.v("flagIdx") < x.v("effectiveFlags.size")),
                And(E.i("step") >= 1, x.v("flagIdx") + E.i("step") <= x.v("effectiveFlags.size"),
                    Implies(E.b("th"), Not(x.b("isWasmComponentTarget(compileTask.target)"))))),
  ("step", "flagIdx + 1 < effectiveFlags.size", "flagIdx + 1 <= effectiveFlags.size"),
  "dropping a value option advances but never past the flag array")

M("cjpm_resolve_install_gate", "cjpm/src/implement/build.cj", "generateResolveData",
  lambda b: dict(scr=at(b, "if (!buildConfig.globalConfig.isSkipScript", "!buildConfig.globalConfig.isSkipScript"),
                 inst=at(b, "if (buildConfig.isInstall", "buildConfig.isInstall")),
  lambda E, x: (True, And(Implies(E.b("scr"), And(Not(x.b("isScriptDep")), Not(x.b("buildConfig.globalConfig.isSkipScript")))),
                Implies(And(x.b("buildConfig.isInstall"), Not(x.b("COMMON_INFO.inWorkspace")), Not(E.b("inst"))),
                        x.v("tomlInfo.pkg.outputType") == x.v("Exe")))),
  ("scr", "&&", "||"), "script dependencies never run scripts and install requires an Exe root")

M("cjpm_scan_source_filter", "cjpm/src/implement/map.cj", "collectCjFilesUnder",
  lambda b: dict(skip=after(b, "let name = entry.name\nif ("), take=after(b, "} else if ("), test=at(b, "if (noTests", "noTests")),
  lambda E, x: (True, And(Implies(And(Not(E.b("skip")), E.b("take"), Not(E.b("test")), x.b("noTests")),
                And(x.b("entry.isRegular()"), x.b('name.endsWith(".cj")'), Not(x.b('name.endsWith("_test.cj")')),
                    x.v("name") != x.c('"target"'), x.v("name") != x.c('".git"'))))),
  ("take", "&&", "||"), "only regular non-test .cj files outside build output reach the dependency map")

M("cjpm_module_root_worklist", "cjpm/src/implement/map.cj", "discoverModuleRoots",
  lambda b: dict(loop=after(b, "while ("), dep=at(b, "if (directoryExists(depAbs)", "directoryExists(depAbs)"),
                 gone=after(b, "{ modDir: String =>\nif ("), seen=after(b, "let canon = getCanonicalPath(modDir)\nif (")),
  lambda E, x: (rng(x, "qi", "queue.size"),
                And(Implies(E.b("loop"), x.v("qi") < x.v("queue.size")),
                    Implies(And(Not(E.b("gone")), Not(E.b("seen"))), And(x.b("directoryExists(modDir)"), Not(x.b("visited.contains(canon)")))),
                    Implies(E.b("dep"), x.b("fileExists(Path(depAbs).join(CONFIG_FILE_NAME).toString())")))),
  ("loop", "qi < queue.size", "qi <= queue.size"), "worklist read is in bounds; each canonical module is enqueued once")

M("cjpm_toml_bool_arms", "cjpm/src/toml/parser.cj", "Parser.value",
  lambda b: dict(t=arms(b, "it.val", "return (TomlBoolean(true)"), f=arms(b, "it.val", "return (TomlBoolean(false)")),
  lambda E, x: (True, And(E.b("t") == (x.v("it.val") == x.c('"true"')), E.b("f") == (x.v("it.val") == x.c('"false"')), Not(And(E.b("t"), E.b("f"))))),
  ("t", '"true"', '"false"'), "TOML booleans decode to the spelled value")

M("cjpm_toml_context_prefix", "cjpm/src/toml/parser.cj", "Parser.addContext",
  lambda b: dict(hi=after(b, "for (i in 0.."), last=after(b, "if (array) {\nlet k = myKey[")),
  lambda E, x: (And(rng(x, "i", "myKey.size"), x.v("myKey.size") >= 1),
                And(Implies(x.v("i") < E.i("hi"), x.v("i") + 1 < x.v("myKey.size")), E.i("last") >= 0, E.i("last") < x.v("myKey.size"),
                    Implies(x.v("i") < E.i("hi"), x.v("i") != E.i("last")))),
  ("hi", "myKey.size - 1", "myKey.size"), "implicit parents exclude the leaf key, which stays in bounds")

M("cjpm_source_set_degree", "cjpm/src/config/cjmp.cj", "constructSourceLocations",
  lambda b: dict(w=after(b, "for (k in graph.keys() where "), i=after(b, "indegree[to] = "), o=after(b, "outdegree[from] = "), r=after(b, "where k != i && k != j) {\nif (")),
  lambda E, x: (rng(x, "indegree[to]", "outdegree[from]"),
                And(E.i("i") - x.v("indegree[to]") == E.i("o") - x.v("outdegree[from]"), E.i("i") == x.v("indegree[to]") + 1,
                    Implies(And(E.b("w"), E.b("r")), And(x.v("k") != x.v("i"), x.v("k") != x.v("j"), x.b("graph[k].contains(j)"))))),
  ("w", "&&", "||"), "edge insertion keeps degree sums equal; a reduction witness is a third node")

M("cjpm_test_link_filter", "cjpm/src/implement/test.cj", "getLinkList",
  lambda b: dict(skip=after(b, "for (r in res.resolves) {\nif ("), own=after(b, "cLibNameList.add(r.rootPkgName)\nif (")),
  lambda E, x: (True, And(Implies(E.b("own"), Not(E.b("skip"))), Implies(Not(E.b("skip")), Or(x.b("requires.contains(r.fullName)"), E.b("own"))))),
  ("skip", "&&", "||"), "the package under test and its requirements are always linked, nothing else is")

# ---------------------------------------------------------------- hle
M("hle_string_literal_escape", "hle/src/tool/util.cj", "toCangjieStringLiteral",
  lambda b: dict(esc=arms(b, "u"), ctl=after(b, "let u = UInt32(c)\nif (")),
  lambda E, x: (rng(x, "u", hi=0x10FFFF),
                Implies(And(Not(E.b("esc")), Not(E.b("ctl"))),
                        And(x.v("u") >= 32, x.v("u") != 0x7F, x.v("u") != 0x22, x.v("u") != 0x24, x.v("u") != 0x5C))),
  ("esc", "0x24", "0x25"), "quote, backslash, '$' and control characters never reach the literal unescaped")

M("hle_exponent_plus_window", "hle/src/tool/common.cj", "dropExponentPlus",
  lambda b: dict(f=after(b, "let plusFollowedByDigit = "), c=after(b, "bytes[k + 1] <= 57\nif ("), h=after(b, "let prevIsExponent = if ("),
                 loop=after(b, "while (")),
  lambda E, x: (And(rng(x, "k", "bytes.size"), E.b("loop"), x.b("plusFollowedByDigit") == E.b("f")),
                And(Implies(E.b("c"), And(x.v("k") - 1 >= 0, x.v("k") + 1 < x.v("bytes.size"), x.v("bytes[k]") == ord("+"))),
                    Implies(E.b("h"), x.v("bytes.size") > 1))),
  ("c", "k >= 1", "k >= 0"), "'+' is dropped only with an in-bounds neighbour on both sides")

M("hle_default_escape_bounds", "hle/src/tool/common.cj", "decodeDefaultEscape",
  lambda b: dict(end=after(b, "if ("), self=at(b, 'if (e == "\\""', 'e == "\\""')),
  lambda E, x: (rng(x, "i", "runes.size"),
                And(Implies(Not(E.b("end")), x.v("i") < x.v("runes.size")), E.on("self", "e", x.c('"$"')), Not(E.on("self", "e", x.c('"n"'))))),
  ("end", "i >= runes.size", "i > runes.size"), "a trailing backslash is rejected before the escape rune is read")

def scanner_step(E, x):
    pos, size, num, rune = map(x.v, ("pos", "s.size", "num", "s[pos]"))
    # Widen before multiplying to check the full representable Int64 range.
    expected = ZeroExt(4, num) * 10 + ZeroExt(4, rune) - ord("0")
    digit_step = And(pos < size, num >= 0, rune >= ord("0"), rune <= ord("9"),
                     ULE(expected, (1 << 63) - 1))
    return And(pos >= 0, size >= 0), And(
        Not(E.b("eos")) == (pos < size),
        E.i("init") == 0,
        Implies(digit_step, ZeroExt(4, E.i("num")) == expected))


M("hle_scanner_first_rune", "hle/src/tool/type_parser.cj", "Scanner.nextToken",
  lambda b: dict(eos=after(b, "skipWhite()\nif ("), init=after(b, "var num = "),
                 num=after(b, "do {\nnum = ")),
  scanner_step, ("eos", "pos >= s.size", "pos > s.size"),
  "the first rune is bounds checked and every representable decimal step is exact")

M("hle_default_tag_window", "hle/src/tool/common.cj", "locateDefaultTag",
  lambda b: dict(tag=after(b, "while (i < size && st.after < 0) {\nif ("), adv=after(b, "let after = "), sl=after(b, "continue\n}\nst.after = after\ncontinue\n}\nif ("), end=at(b, "if (st.inBlock", "st.inBlock")),
  lambda E, x: (rng(x, "i", "size"),
                And(Implies(E.b("tag"), And(x.v("i") + 7 < x.v("size"), E.i("adv") <= x.v("size"))), E.i("adv") == x.v("i") + len("@default"),
                    Implies(Or(E.b("sl"), E.b("end")), x.v("i") + 1 < x.v("size")))),
  ("tag", "i + 8 <= size", "i + 7 <= size"), "the 8-byte @default tag and comment markers are matched inside the buffer")

M("hle_default_value_trim", "hle/src/tool/common.cj", "extractDefaultValueText",
  lambda b: dict(star=at(b, "if (value.size", "value.size"), cut=after(b, "value[value.size - 1] == 47) {\nvalue = value[.."), blank=after(b, "if (st.inBlock) {\nwhile ("), skip=after(b, "var v = st.after\nwhile (")),
  lambda E, x: (rng(x, "value.size", "v", "size"),
                And(Implies(E.b("star"), And(E.i("cut") >= 0, E.i("cut") == x.v("value.size") - 2)),
                    Implies(E.b("blank"), x.v("value.size") >= 1), Implies(E.b("skip"), x.v("v") < x.v("size")))),
  ("star", "value.size >= 2", "value.size >= 1"), "stripping the closing comment marker never underflows the slice")

# ---------------------------------------------------------------- cjlint
M("cjlint_json_surrogate_pair", "cjlint/src/Json.cj", "JsonReader.stringValue",
  lambda b: dict(hi=after(b, "var cp = hex4()\nif ("), bad=after(b, "let low = hex4()\nif ("), cp=after(b, "{ error() }\ncp = "), lone=after(b, "} else if (")),
  lambda E, x: (rng(x, "cp", "low", hi=0xFFFF),
                And(Implies(And(E.b("hi"), Not(E.b("bad"))), And(E.i("cp") >= 0x10000, E.i("cp") <= 0x10FFFF,
                        ((E.i("cp") - 0x10000) >> 10) + 0xD800 == x.v("cp"), ((E.i("cp") - 0x10000) & 0x3FF) + 0xDC00 == x.v("low"))),
                    Implies(And(Not(E.b("hi")), Not(E.b("lone"))), Or(x.v("cp") < 0xD800, x.v("cp") > 0xDFFF)))),
  ("cp", "<< 10", "<< 9"), "surrogate decoding is a bijection onto U+10000..U+10FFFF; lone surrogates are rejected")

def interval_direction(E, x):
    def both(first, second):
        return And([Or(x.v(op) == x.c("TokenKind." + first), x.v(op) == x.c("TokenKind." + second))
                    for op in ("left.op", "right.op")])
    return True, E.b("ret") == And(x.v("a") == x.v("b"), Or(both("LT", "LE"), both("GT", "GE")))


M("cjlint_comparison_interval_direction", "cjlint/src/ComparisonRules.cj", "comparisonInterval",
  lambda b: dict(ret=at(b, "return a == b", "a == b")), interval_direction,
  ("ret", "left.op == TokenKind.LE", "left.op == TokenKind.GE"), "only same-direction chains over one variable form an interval")

M("cjlint_responsibility_quote_parity", "cjlint/src/FunctionRules.cj", "responsibilityLines",
  lambda b: dict(q=at(b, "if (single %", "single %"), cr=after(b, "{ raw[.."), close=after(b, 'line.lastIndexOf("*/")) {\nif (')),
  lambda E, x: (And(rng(x, "single", "double", "raw.size", "end", "start"), Implies(x.b('raw.endsWith("\\r")'), x.v("raw.size") >= 1)),
                And(Implies(Not(E.b("q")), And(x.v("single") & 1 == 0, x.v("double") & 1 == 0)),
                    Implies(x.b('raw.endsWith("\\r")'), E.i("cr") >= 0), Implies(E.b("close"), x.v("end") > x.v("start")))),
  ("q", "||", "&&"), "a comment opener is honoured only when both quote parities are even")

M("cjlint_file_name_charset", "cjlint/src/SyntaxRules.cj", "checkFileName",
  lambda b: dict(low=after(b, "for (c in stem.toArray()) {\nif ("), bad=after(b, "{ hasLetter = true }\nelse if ("), rep=after(b, "file.begin.fileID, 1, 1)\nif (")),
  lambda E, x: (byte(x, "c"),
                And(Implies(And(Not(E.b("low")), Not(E.b("bad"))), Or(And(x.v("c") >= 48, x.v("c") <= 57), x.v("c") == 95)),
                    Implies(And(x.v("c") >= 65, x.v("c") <= 90), And(Not(E.b("low")), E.b("bad"))),
                    Implies(Not(E.b("rep")), And(x.b("valid"), x.b("hasLetter"))))),
  ("bad", "c <= b'9'", "c <= b'Z'"), "uppercase or punctuation always invalidates a source file name")

M("cjlint_flow_spec_match", "cjlint/src/TaintRules.cj", "FlowFunctionSpec.matches",
  lambda b: dict(miss=after(b, "types.ReadFunction(id)\nif ("), par=at(b, "if (parent !=", "parent !=")),
  lambda E, x: (True, And(Not(E.b("miss")) == And(x.v("flowString(types, function.sourceName)") == x.v("name"),
                Or(x.v("packageName") == x.c('"NOT_CARE"'), x.v("packageName") == x.v("flowString(types, function.packageName)"))),
                Implies(x.v("parent") == x.c('"ANY_TYPE"'), Not(E.b("par"))))),
  ("miss", '"NOT_CARE" &&', '"NOT_CARE" ||'), "a taint spec matches only its function name and package, wildcards excepted")

M("cjlint_restricted_keyword_arms", "cjlint/src/RestrictedSyntaxRules.cj", "restrictedNodeKeyword",
  lambda b: dict(w=arms(b, "node.astKind", '"While"'), m=arms(b, "node.astKind", '"Match"'), s=arms(b, "node.astKind", '"Struct"')),
  lambda E, x: (True, And(E.b("w") == Or(x.v("node.astKind") == x.c("ASTKind.WHILE_EXPR"), x.v("node.astKind") == x.c("ASTKind.DO_WHILE_EXPR")),
                Not(And(E.b("w"), E.b("m"))), Not(And(E.b("s"), E.b("m"))))),
  ("w", "ASTKind.DO_WHILE_EXPR", "ASTKind.MATCH_EXPR"), "both loop forms map to While and keyword arms are disjoint")

# ---------------------------------------------------------------- cjcov
M("cjcov_test_scan_delimiter", "cjcov/src/core/parsecov.cj", "TestAnnotationScanner.scan",
  lambda b: dict(esc=after(b, "if (!delimiter.isEmpty()) {\nif ("), hash=after(b, "var start = i\nwhile ("), cl=after(b, "} else if (depth > 0) {\nif (")),
  lambda E, x: (rng(x, "start", "i", "source.size"),
                And(Implies(E.b("hash"), x.v("start") - 1 >= 0), Implies(E.b("esc"), Not(x.b('delimiter.endsWith("#")'))),
                    Implies(E.b("cl"), x.v("ch") == ord("*")))),
  ("hash", "start > 0", "start >= 0"), "raw-string '#' look-behind never indexes before the line; raw strings ignore backslash")

def gcov_header(E, x):
    count = x.v("segments.size")
    limit = E.i("limit")
    source = x.b('segments[GCOV_SOURCE_SEGMENT_NUM].toAsciiLower().trimAscii().startsWith("source")')
    pre = And(x.v("GCOV_SPLIT_NUM") == limit, count >= 1, count <= limit, x.v("srcFileName.size") >= 0)
    return pre, And(
        Not(E.b("bad")) == And(count == limit, source),
        Implies(count == limit, And(E.i("label") >= 0, E.i("label") < count)),
        Implies(Not(E.b("bad")), And(E.i("path") >= 0, E.i("path") < count)),
        Implies(Not(E.b("none")), x.v("srcFileName.size") > 0))


M("cjcov_gcov_head_reject", "cjcov/src/core/parsecov.cj", "parseGcovHead",
  lambda b: dict(bad=at(b, "if (segments.size", "segments.size"), none=at(b, "if (srcFileName.size", "srcFileName.size"),
                 limit=after(b, "let GCOV_SPLIT_NUM = "), label=after(b, "let GCOV_SOURCE_SEGMENT_NUM = "),
                 path=after(b, "let GCOV_SEGMENT_SOURCE_PATH = ")),
  gcov_header, ("bad", "||", "&&"), "a complete source header has valid label and path indices",
  bindings=("GCOV_SPLIT_NUM", "GCOV_SOURCE_SEGMENT_NUM", "GCOV_SEGMENT_SOURCE_PATH"))

M("cjcov_build_nonempty_report", "cjcov/src/main.cj", "covBuild",
  lambda b: dict(nof=at(b, "if (allGcovFiles.size", "allGcovFiles.size"), nod=at(b, "if (covdata.size", "covdata.size"), rm=at(b, "if (!options.keep", "!options.keep")),
  lambda E, x: (rng(x, "allGcovFiles.size", "covdata.size"),
                And(Implies(And(Not(E.b("nof")), Not(E.b("nod"))), And(x.v("allGcovFiles.size") > 0, x.v("covdata.size") > 0)),
                    Implies(x.b("options.keep"), Not(E.b("rm"))))),
  ("nod", "== 0", "!= 0"), "reports are generated only from non-empty data and --keep suppresses deletion")

# ---------------------------------------------------------------- cjfmt
M("cjfmt_layout_chain_root", "cjfmt/src/Layout.cj", "Layout.init",
  lambda b: dict(short=after(b, "in syntax.chains) {\nif ("), root=after(b, "let root = chain["), open=after(b, "let t = syntax.tokens[i]\nif ("), close=after(b, "{ stack.add(i) }\nelse if ("), top=after(b, "stack.remove(at: ")),
  lambda E, x: (rng(x, "chain.size", "stack.size"),
                And(Implies(Not(E.b("short")), And(E.i("root") >= 1, E.i("root") < x.v("chain.size"))), Not(And(E.b("open"), E.b("close"))),
                    Implies(x.v("stack.size") > 0, And(E.i("top") >= 0, E.i("top") < x.v("stack.size"))))),
  ("short", "chain.size < 2", "chain.size < 0"), "chain root and bracket-stack top are in bounds; open and close tokens are disjoint")

M("cjfmt_main_target_name", "cjfmt/src/Main.cj", "main",
  lambda b: dict(src=after(b, '} else {\nif (') , parent=at(b, "if (!parent.isEmpty()", "!parent.isEmpty()"), out=at(b, 'if (!target.endsWith(".cj")', '!target.endsWith(".cj")')),
  lambda E, x: (rng(x, "action.input.size", "target.size"),
                And(Implies(Not(E.b("src")), And(x.b('action.input.endsWith(".cj")'), x.v("action.input.size") > len(".cj"))),
                    Implies(Not(E.b("out")), x.v("target.size") - len(".cj") >= 1),
                    Implies(And(Not(E.b("parent")), Not(x.b("parent.isEmpty()"))), x.b("exists(parent)")))),
  ("src", "action.input.size < 4", "action.input.size < 3"), "formatting input and output names have a non-empty stem")

M("cjfmt_fill_penalty_budget", "cjfmt/src/Document.cj", "FillCollector.collect",
  lambda b: dict(lim=after(b, "visits++\nif ("), pen=after(b, "next += ", True)),
  lambda E, x: (rng(x, "visits", 'Renderer(width, "\\n").flatSize(doc, width)', "indent", "width"),
                And(Implies(Not(E.b("lim")), x.v("visits") <= 1 << 17), E.i("pen") > 0,
                    (E.i("pen") >= 1000) == (x.v('Renderer(width, "\\n").flatSize(doc, width)') + x.v("indent") <= x.v("width")))),
  ("pen", "+ indent <= width", "+ indent < width"), "groups that exactly fit keep the strong break penalty; traversal is bounded")

M("cjfmt_openat_leaf_component", "cjfmt/src/Directory.cj", "openFormatPath",
  lambda b: dict(f=after(b, "let folder = "), mk=at(b, "if (next < 0", "next < 0"), cl=after(b, "{ throw unsafePath(relative) }\nif (")),
  lambda E, x: (And(rng(x, "i", "parts.size"), x.v("i") < x.v("parts.size"), x.b("folder") == E.b("f")),
                And(E.b("f") == Or(x.b("directory"), x.v("i") != x.v("parts.size") - 1), Implies(E.b("mk"), And(x.b("create"), x.b("folder"))),
                    Implies(x.v("current") == x.v("parent"), Not(E.b("cl"))))),
  ("f", "i + 1 < parts.size", "i + 1 <= parts.size"), "only the last component is opened as a file; the caller's fd is never closed")
