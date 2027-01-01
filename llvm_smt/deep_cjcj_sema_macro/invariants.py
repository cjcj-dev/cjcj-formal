"""Handcrafted invariants: a specification over the live outcome plus a source mutation that must break it."""
from collections import namedtuple

import z3
from props import And, BV, Implies, Not, Or, T, ULE, const, isSome, part, unwrap

Inv = namedtuple("Inv", "id topic qualified line says spec old new unit")
ALL = []


def group(topic, qualified, line, *rows):
    for id, says, spec, old, new, *unit in rows:
        ALL.append(Inv(id, topic, qualified, line, says, spec, old, new, unit[0] if unit else "body"))


ret = lambda u: T(u.ret)
has = lambda u, *a: T(u.val(*a))
opt = lambda u, *a: isSome(u.val(*a))
same = lambda u, pat: u.apps(pat)[0] == u.apps(pat)[1]
kind = lambda u, *ks: Or([u.val("Kind") == const("ExprKind." + k) for k in ks])
HP = "HomePlan."
c = const("p_c")
letter = Or(And(c >= 97, c <= 122), And(c >= 65, c <= 90), c == 95)

L = "lexical"
group(L, "IsASCIIIdStart", 372,
  ("ascii_start_accepts", "every ASCII letter and _ starts an identifier", lambda u: Implies(And(ULE(c, 127), letter), ret(u)), "c1 <= UInt32(b'z')", "c1 < UInt32(b'z')"),
  ("ascii_start_rejects", "no other ASCII character starts an identifier", lambda u: Implies(And(ULE(c, 127), Not(letter)), Not(ret(u))), "b'_'", "b'$'"))
group(L, "IsASCIIIdContinue", 378,
  ("ascii_continue", "continue is digit or start", lambda u: ret(u) == Or(has(u, "IsDigit"), has(u, "IsASCIIIdStart")), "||", "&&"))
group(L, "IsCangjieIdentifier", 398,
  ("ident_empty", "the empty string is not an identifier", lambda u: Implies(has(u, "isEmpty", "p_str"), Not(ret(u))), "if (str.isEmpty())", "if (!str.isEmpty())"),
  ("ident_bad_utf8", "failed UTF-8 conversion is rejected", lambda u: Implies(part(u.val("ConvertUTF8ToUTF32"), 0) != const("ConversionResult.OK"), Not(ret(u))), "status != ConversionResult.OK ||", "status == ConversionResult.OK ||"),
  ("ident_keyword", "a keyword needs the contextual flag", lambda u: Implies(And(u.did("IsKeyword"), has(u, "IsKeyword"), Not(T(const("p_useContextualKeyWords")))), Not(ret(u))), "useContextualKeyWords && Is", "useContextualKeyWords || Is"),
  ("ident_contextual", "an accepted keyword is contextual", lambda u: Implies(And(u.did("IsKeyword"), has(u, "IsKeyword"), ret(u)), has(u, "IsContextualKeyword")), "&& IsContextualKeyword(str)", "|| IsContextualKeyword(str)"),
  ("ident_first_char", "first character must be a start character", lambda u: Implies(T(const("in_first")), (u.kind == 1) == And(Not(has(u, "IsASCIIIdStart")), Not(has(u, "IsCJXIDStart")))), "!IsASCIIIdStart(codepoint) &&", "!IsASCIIIdStart(codepoint) ||", "for0"),
  ("ident_next_char", "later characters must be continue characters", lambda u: Implies(Not(T(const("in_first"))), (u.kind == 1) == And(Not(has(u, "IsASCIIIdContinue")), Not(has(u, "IsXIDContinue")))), "!IsASCIIIdContinue(codepoint) &&", "!IsASCIIIdContinue(codepoint) ||", "for0"),
  ("ident_first_once", "the first-character state is left after one step", lambda u: Implies(u.kind == 0, u.state[0] == 0), "first = false", "first = true", "for0"))

C = "chir_lowering"
group(C, HP + "Create", 46,
  ("home_off_o0", "no home plan at O0", lambda u: Implies(u.val("R:optimizationLevel") == const("OptimizationLevel.O0"), Not(u.some())), "== OptimizationLevel.O0", "!= OptimizationLevel.O0"),
  ("home_off_debug", "no home plan in debug builds", lambda u: Implies(has(u, "R:enableCompileDebug"), Not(u.some())), "|| options.enableCompileDebug", "&& options.enableCompileDebug"),
  ("home_sret_only", "sret local is planned only for sret functions", lambda u: Implies(u.did("PlanSretLocal"), has(u, "IsSRet")), "if (cgFunc.IsSRet())", "if (!cgFunc.IsSRet())"),
  ("home_every_block", "each block is planned", lambda u: u.did("PlanBlock", None, const("item")), "plan.PlanBlock(id)", "()", "for0"))
group(C, HP + "HomeLayout", 58,
  ("layout_no_ref", "references have no home", lambda u: Implies(has(u, "IsRef"), Not(u.some())), "valueTy.IsRef() ||", "!valueTy.IsRef() ||"),
  ("layout_aggregate", "a home is a tuple or struct", lambda u: Implies(u.some(), Or(has(u, "IsTuple"), has(u, "IsStruct"))), "|| !(valueTy", "|| (valueTy"),
  ("layout_not_null", "a home layout is not null", lambda u: Implies(u.some(), Not(has(u, "isNull"))), "layout.isNull() ||", "!layout.isNull() ||"),
  ("layout_no_gc_ref", "a home holds no GC reference", lambda u: Implies(u.some(), Not(has(u, "IsTypeContainsRef"))), "|| builder.IsTypeContainsRef", "|| !builder.IsTypeContainsRef"),
  ("layout_sized", "a home has a positive size", lambda u: Implies(u.some(), unwrap(u.val("GetSize")) > 0), "?? 0) <= 0", "?? 0) < 0"),
  ("layout_not_opaque", "a home is not an opaque struct", lambda u: Implies(u.some(), u.val("LLVMIsOpaqueStruct") == 0), "LLVMIsOpaqueStruct(layout) } != 0", "LLVMIsOpaqueStruct(layout) } == 0"))
group(C, HP + "SameLayout", 69,
  ("same_left_none", "a missing left layout never matches", lambda u: Implies(Not(isSome(const("p_left"))), Not(ret(u))), "left ?? return false", "left ?? return true"),
  ("same_right_none", "a missing right layout never matches", lambda u: Implies(Not(isSome(const("p_right"))), Not(ret(u))), "right ?? return false", "right ?? return true"),
  ("same_handle", "two layouts match when their handles are equal", lambda u: Implies(And(isSome(const("p_left")), isSome(const("p_right"))), ret(u) == same(u, "toUIntNative")), "l.toUIntNative() ==", "l.toUIntNative() !="))
group(C, HP + "SoleUser", 80,
  ("sole_one_user", "a sole user requires a user count of one", lambda u: Implies(u.some(), u.val("UserCount") == 1), "!= 1", "== 0"),
  ("sole_counts_operands", "each operand naming the value is counted once", lambda u: u.state[0] == const("in_seen") + z3.If(same(u, "R:id"), BV(1, 64), BV(0, 64)), ".id == value.id", ".id != value.id", "for0"))
group(C, HP + "LocalOf", 90,
  ("local_is_allocate", "a local comes from ALLOCATE", lambda u: Implies(opt(u, "DefExpr"), u.did("OfKind", None, const("ExprKind.ALLOCATE"))), "ExprKind.ALLOCATE", "ExprKind.LOAD"))
group(C, HP + "IsUnaliased", 96,
  ("alias_unknown_use", "any other use aliases the address", lambda u: Implies(Not(kind(u, "LOAD", "STORE", "STORE_ELEMENT_REF")), u.kind == 1), "case _ => return false", "case _ => ()", "for0"),
  ("alias_stored_address", "storing the address itself aliases it", lambda u: Implies(And(kind(u, "STORE"), Not(kind(u, "LOAD")), same(u, "R:id")), u.kind == 1), "user.Operand(0).id == address.id", "user.Operand(0).id != address.id", "for0"))
group(C, HP + "FieldLayout", 109,
  ("field_in_range", "a field layout needs an index in range", lambda u: Implies(u.some(), const("p_index") < u.val("R:size")), "index >= fields.size", "index > fields.size"))
group(C, HP + "IsPlace", 161,
  ("place_is_store", "only STORE and STORE_ELEMENT_REF are places", lambda u: Implies(ret(u), kind(u, "STORE", "STORE_ELEMENT_REF")), "store.Kind() != ExprKind.STORE_ELEMENT_REF", "store.Kind() == ExprKind.STORE_ELEMENT_REF"),
  ("place_unaliased", "a place is unaliased", lambda u: Implies(ret(u), has(u, "IsUnaliased")), "!IsUnaliased(address)", "IsUnaliased(address)"),
  ("place_local", "a place is a local slot", lambda u: Implies(ret(u), opt(u, "LocalOf")), "LocalOf(address) ?? return false", "LocalOf(address) ?? return true"),
  ("place_same_layout", "a whole store has the value's layout", lambda u: Implies(And(ret(u), kind(u, "STORE")), has(u, "SameLayout")), "(whole && !SameLayout", "(whole && SameLayout"),
  ("place_dominated", "the slot is allocated before the first write", lambda u: Implies(And(ret(u), opt(u, "get")), unwrap(u.val("get")) < const("p_first")), "at >= first", "at > first"),
  ("place_no_interleaved_use", "no use lies between the first write and the store", lambda u: Implies(And(u.kind == 0, opt(u, "get")), Or(unwrap(u.val("get")) < u.val("G:first"), unwrap(u.val("get")) >= u.val("G:end"))), "at < end", "at > end", "for0"))
group(C, HP + "PlanBorrow", 181,
  ("borrow_sole_user", "a borrowed load has a sole user", lambda u: Implies(u.did("add"), opt(u, "SoleUser")), "SoleUser(value) ?? return ()", "SoleUser(value) ?? load"),
  ("borrow_same_block", "the user is in the planned block", lambda u: Implies(u.did("add"), has(u, "contains")), "!positions.contains(user.id)", "positions.contains(user.id)"),
  ("borrow_same_layout", "source and value share a layout", lambda u: Implies(u.did("add"), has(u, "SameLayout")), "if (!SameLayout(HomeLayout(local", "if (SameLayout(HomeLayout(local"),
  ("borrow_user_kind", "the user is a STORE or TUPLE", lambda u: Implies(u.did("add"), kind(u, "STORE", "TUPLE")), "case _ => return", "case _ => ()"),
  ("borrow_no_clobber", "only pure reads lie between load and user", lambda u: Implies(u.kind == 0, kind(u, "LOAD", "CONSTANT", "FIELD", "GET_ELEMENT_REF")), "ExprKind.CONSTANT", "ExprKind.APPLY", "while0"))
group(C, HP + "PlanSretLocal", 208,
  ("sret_borrowed", "the sret load is borrowed", lambda u: Implies(u.did("S:sretLocal"), has(u, "contains")), "!borrows.contains(load.id)", "borrows.contains(load.id)"),
  ("sret_then_exit", "the sret store is followed by EXIT", lambda u: Implies(u.did("S:sretLocal"), Or([k == const("ExprKind.EXIT") for k in u.apps("Kind")])), ".Kind() != ExprKind.EXIT", ".Kind() == ExprKind.EXIT"),
  ("sret_is_store", "the result is written by STORE", lambda u: Implies(u.did("S:sretLocal"), kind(u, "STORE")), "store.Kind() != ExprKind.STORE", "store.Kind() == ExprKind.STORE"),
  ("sret_known_uses", "the local has only known uses", lambda u: Implies(u.kind != 1, kind(u, "LOAD", "STORE", "STORE_ELEMENT_REF", "GET_ELEMENT_REF", "APPLY", "TRY_APPLY")), "ExprKind.TRY_APPLY", "ExprKind.TUPLE", "for0"))
group(C, HP + "PlanLifetime", 229,
  ("life_not_wasm", "no lifetime plan on wasm", lambda u: Implies(u.did("setidx"), Not(has(u, "IsWasm"))), "if (cgMod", "if (!cgMod"),
  ("life_last_known", "a last use has a position", lambda u: Implies(u.did("setidx"), u.val("loop0.last") >= 0), "last >= 0", "last <= 0"),
  ("life_max", "the last use only moves forward", lambda u: Implies(u.kind == 0, Or([s >= const("in_last") for s in u.state])), "at > last", "at < last", "for0"),
  ("life_unknown_use", "a use outside the block cancels the plan", lambda u: Implies(Not(opt(u, "get")), u.kind == 1), "?? return ()", "?? 0", "for0"))
group(C, HP + "SretArgument", 253,
  ("sretarg_layout", "the sret attribute type is the layout", lambda u: Implies(u.some(), same(u, "toUIntNative")), "storage.toUIntNative() !=", "storage.toUIntNative() =="),
  ("sretarg_attr", "the sret attribute exists", lambda u: Implies(u.some(), opt(u, "GetTypeAttributeValueAtIndex")), '"sret") ?? return None', '"sret") ?? layout'))
group(C, HP + "Destination", 261,
  ("dest_planned", "a destination needs a planned parent or store", lambda u: Implies(u.some(), Or([isSome(g) for g in u.apps("get")])), "stores.get(expr.id) ?? return None", "stores.get(expr.id) ?? expr.id"),
  ("dest_mapped", "a store destination has a mapped slot", lambda u: Implies(And(u.some(), Not(opt(u, "get"))), opt(u, "GetMappedValue")), "GetMappedValue(store.Operand(1)) ?? return None", "GetMappedValue(store.Operand(1)) ?? local"))
group(C, HP + "FieldAddress", 286,
  ("gep_struct", "struct fields use a physical-index GEP", lambda u: u.did("CreateStructGEP") == has(u, "IsStruct"), "!ty.IsStruct()", "ty.IsStruct()"))
group(C, HP + "Storage", 300,
  ("storage_cached", "a recorded root is returned", lambda u: Implies(opt(u, "get"), u.ret == unwrap(u.val("get"))), "return root }", "return expr }"),
  ("storage_lifetime", "every home alloca starts a lifetime", lambda u: u.did("CreateEntryAlloca") == u.did("StartLifetime"), "StartLifetime(expr, root)", "()"),
  ("storage_recorded", "the root is recorded before its lifetime starts", lambda u: u.before("setidx", "StartLifetime"), "roots[expr.id] = root", "()"),
  ("storage_in_place", "an in-place destination needs no alloca", lambda u: Implies(opt(u, "Destination"), Not(u.did("CreateEntryAlloca"))), "{ return address }", "{ placed.add(address) }"))
group(C, HP + "TakeStorage", 310,
  ("take_needs_layout", "storage is taken only for homes", lambda u: u.did("Storage") == opt(u, "HomeLayout"), ".isNone()", ".isSome()"),
  ("take_placed", "a value is placed when it has no own root", lambda u: u.did("add") == And(opt(u, "HomeLayout"), Not(has(u, "contains"))), "!roots.contains", "roots.contains"))
group(C, HP + "TakeCallStorage", 318,
  ("call_is_apply", "only APPLY takes call storage", lambda u: Implies(u.some(), kind(u, "APPLY")), "!= ExprKind.APPLY", "== ExprKind.APPLY"),
  ("call_marks_placed", "taking call storage marks the call placed", lambda u: u.some() == u.did("add"), "placed.add(call.id)", "()"))
group(C, HP + "IsPlacedOperand", 327,
  ("operand_field", "a placed operand matches the field index", lambda u: Implies(ret(u), part(unwrap(u.val("get")), 1) == const("p_index")), "field == index", "field != index"),
  ("operand_placed", "a placed operand was placed", lambda u: Implies(ret(u), has(u, "contains")), "placed.contains(source.id) &&", "placed.contains(source.id) ||"))
group(C, HP + "IsPlacedStore", 333,
  ("store_placed", "a skipped store has a placed source", lambda u: Implies(ret(u), has(u, "contains")), "placed.contains(source.id) &&", "placed.contains(source.id) ||"))
group(C, HP + "IsBorrowed", 338,
  ("borrowed_lookup", "IsBorrowed is set membership", lambda u: ret(u) == has(u, "contains"), "borrows.contains", "!borrows.contains"))
group(C, HP + "LocalStorage", 340,
  ("sret_slot_only", "only the sret local maps to the sret argument", lambda u: Implies(u.some(), u.val("R:id") == u.val("G:sretLocal")), "allocate.id != sretLocal", "allocate.id == sretLocal"))
group(C, HP + "StartLifetime", 345,
  ("marker_alloca", "markers are emitted for allocas", lambda u: Implies(u.did("EmitMarker"), Not(has(u, "isNull"))), "if (unsafe { LLVMIsAAllocaInst", "if (!unsafe { LLVMIsAAllocaInst"),
  ("marker_layout", "the alloca has the home layout", lambda u: Implies(u.did("EmitMarker"), has(u, "SameLayout")), "if (!SameLayout", "if (SameLayout"),
  ("marker_paired", "a started lifetime has a pending end", lambda u: u.did("EmitMarker") == u.did("add"), "pendingEnds[last].add(storage)", "()"))
group(C, HP + "EndLifetimes", 356,
  ("end_removed", "ended lifetimes leave the pending table", lambda u: Implies(And(u.kind == 0, opt(u, "get")), u.did("remove")), "pendingEnds.remove(user.id)", "()"),
  ("end_marker", "each pending storage gets an end marker", lambda u: u.did("EmitMarker", const('str:"llvm.lifetime.end"'), const("item")), '"llvm.lifetime.end"', '"llvm.lifetime.start"', "for0"))
group(C, "ChirFuncArena.hasProvisionalIds", 256,
  ("arena_mutable", "the arena is checked mutable before the store", lambda u: u.before("Mutable", "S:provisional"), "Mutable()", "()", "set"),
  ("arena_patch_only", "clearing is guarded before the store", lambda u: u.before("ArenaRequire", "S:provisional"), 'ArenaRequire(value || !provisional, "only patching can clear pending arena IDs")', "()", "set"),
  ("arena_stored", "the setter stores its argument", lambda u: u.final("provisional") == const("p_value"), "provisional = value", "provisional = true", "set"))
for name, line, tag in (("ReplaceSplitCache", 55, "split"), ("AtomicReplaceFile", 31, "cgu")):
    group("cache_replace", name, line,
      (tag + "_converted", "the move runs after both path conversions succeed", lambda u: Implies(u.did("MoveFileExW"), And([x != 0 for x in u.apps("MultiByteToWideChar")])), "+ 1)) != 0", "+ 1)) == 0"),
      (tag + "_result", "success means the move succeeded", lambda u: Implies(ret(u), u.val("MoveFileExW") != 0), "replaceExisting) != 0", "replaceExisting) == 0"))
group("cache_replace", "HasClosedInterfaceTables", 34,
  ("bitcode_path", "the native query never sees a null path", lambda u: Implies(u.did("LLVMSelfhostHasClosedInterfaceTables"), Not(has(u, "isNull"))), "!name.value.isNull()", "name.value.isNull()"))

M = "macro"
INVALID = const("INVALID_POSITION")
pos = const("p_pos")
group(M, "Node.GetMacroCallNewPos", 610,
  ("newpos_mapped", "a new position comes from the origin map", lambda u: Or([u.ret == u.val("G:INVALID_POSITION") if u.apps("G:INVALID_POSITION") else u.ret == INVALID] + [u.ret == unwrap(f) for f in u.apps("FindPositionByUInt64Key")]), "return pos", "return originPos"))
group(M, "MacroCallDiagInfo.MapPos", 173,
  ("map_custom", "custom annotations keep the position", lambda u: Implies(has(u, "IsCustomAnnotation"), u.ret == pos), "if (IsCustomAnnotation())", "if (!IsCustomAnnotation())"),
  ("map_other_file", "positions of other files are kept", lambda u: Implies(Not(same(u, "R:fileID")), u.ret == pos), "macroCallBegin.fileID != pos.fileID", "macroCallBegin.fileID == pos.fileID"),
  ("map_other_line", "outside the current file another line is kept", lambda u: Implies(And(Not(has(u, "G:isCurFile")), Not(same(u, "R:line"))), u.ret == pos), "!isCurFile && pos.line", "isCurFile && pos.line"))
group(M, "Parser.PopulateMacroOriginPositions", 491,
  ("origin_attr", "each attribute token is recorded", lambda u: u.did("put"), "invocation.macroCallDiagInfo.originPosMap.put(attrToken.Begin().Hash32(), attrToken.Begin())", "()", "for0"),
  ("origin_interpolation", "string tokens record interpolation positions", lambda u: u.did("ParseInterplationString2OriginPosMap") == Or([u.val("R:kind") == const("TokenKind." + k) for k in ("STRING_LITERAL", "MULTILINE_STRING")]), "== TokenKind.STRING_LITERAL ||", "== TokenKind.STRING_LITERAL &&", "for1"),
  ("origin_arg_first", "the token is recorded before its interpolations", lambda u: u.before("put", "ParseInterplationString2OriginPosMap"), "invocation.macroCallDiagInfo.originPosMap.put(argToken.Begin().Hash32(), argToken.Begin())", "()", "for1"))
parsed = lambda u: u.did("ParseDecl")
group(M, "CheckMacroCallArgs", 443,
  ("args_ready", "only READY calls are checked", lambda u: Implies(u.did("RequireInvocation"), u.val("R:status") == const("MacroEvalStatus.READY")), "!= MacroEvalStatus.READY", "== MacroEvalStatus.READY"),
  ("args_forward", "parser diagnostics are forwarded after every parse", lambda u: parsed(u) == u.did("forwardEvaluationParserDiagnostics"), "forwardEvaluationParserDiagnostics(parserDiag, diag)", "()"),
  ("args_fail", "a parse error fails the call", lambda u: u.did("set.status") == And(parsed(u), u.val("GetErrorCount") != 0), "> 0u64", ">= 0u64"),
  ("args_outermost", "the outermost call is not reparsed", lambda u: Implies(has(u, "R:isOuterMost"), Not(parsed(u))), "macCall.isOuterMost ||", "!macCall.isOuterMost ||"))

S = "sema_typecheck"
group(S, "SynBinaryOperand", 232,
  ("syn_once", "the operand is synthesised once", lambda u: Implies(isSome(const("p_synthesizer")), u.count("apply") == 1), "return syn(expr)", "return expr"))
group(S, "ChkBinaryOperand", 240,
  ("chk_order", "the checker gets target then operand", lambda u: u.did("apply", None, const("p_target"), const("p_expr")), "return chk(target, expr)", "return chk(expr, target)"))
group(S, "SynLogicalExpr", 898,
  ("logical_left", "a missing left operand is invalid", lambda u: Implies(Not(opt(u, "R:leftExpr")), And(u.did("BinaryInvalid"), Not(u.did("SetTy")))), "ok = false", "ok = true"),
  ("logical_right", "a missing right operand is invalid", lambda u: Implies(Not(opt(u, "R:rightExpr")), And(u.did("BinaryInvalid"), Not(u.did("SetTy")))), "ok = rightOk && ok\n    } else {\n        ok = false", "ok = rightOk && ok\n    } else {\n        ok = true"),
  ("logical_typed", "the result is typed exactly when valid", lambda u: Implies(u.kind == 1, u.did("SetTy") == Not(u.did("BinaryInvalid"))), "be.SetTy(boolTy)", "()"),
  ("logical_both", "both operands are checked even if the left one fails", lambda u: Implies(And(opt(u, "R:leftExpr"), opt(u, "R:rightExpr")), u.count("apply") == 2), "let rightOk = checker", "let rightOk = ok && checker"))
group(S, "SynFlowExpr", 358,
  ("flow_cached", "a correct cached type is reused", lambda u: Implies(And(opt(u, "GetTy"), has(u, "IsTyCorrect")), Not(u.did("apply"))), "if (Ty.IsTyCorrect(existingTy))", "if (!Ty.IsTyCorrect(existingTy))"),
  ("flow_operands", "a missing operand opens no constraint scope", lambda u: Implies(Or(Not(opt(u, "R:leftExpr")), Not(opt(u, "R:rightExpr"))), Not(u.did("CommitScope"))), "|| (let None <- be.rightExpr)", "&& (let None <- be.rightExpr)"),
  ("flow_reset", "constraints are reset only after an error", lambda u: Implies(u.did("Reset"), has(u, "HasError")), "if (ds.HasError())", "if (!ds.HasError())"))
group(S, "SynFlowExpr", 934,
  ("flow_invalid", "a failed flow expression is diagnosed and invalid", lambda u: u.did("DiagnoseForBinaryExpr") == u.did("BinaryInvalid"), "let _ = BinaryInvalid(be)", "()"))
for line, tag in ((7, "ctx"), (123, "ast")):
    group(S, "TypeChecker.SynthesizeAndReplaceIdealTy", line,
      (tag + "_valid", "valid means no suppressed error", lambda u: Implies(ret(u), Not(has(u, "HasError"))), "!ds.HasError()", "ds.HasError()"),
      (tag + "_correct", "valid means the type is correct", lambda u: Implies(ret(u), has(u, "IsTyCorrect")), "valid = Ty.IsTyCorrect", "valid = !Ty.IsTyCorrect"),
      (tag + "_report", "diagnostics are reported exactly once", lambda u: u.count("ReportDiag") == 1, "ds.ReportDiag()", "()"))

V = "visibility"
keep = lambda u: Implies(Not(opt(u, "map")), Not(ret(u)))
group(V, "RemoveMembersShouldNotInherit", 177,
  ("inherit_private", "exactly private members are removed", lambda u: ret(u) == has(u, "TestAttr", "p_decl", "Attribute.PRIVATE"), "decl.TestAttr", "!decl.TestAttr", "lambda1"),
  ("inherit_no_decl", "a member without a declaration is kept", keep, "?? false", "?? true", "lambda0"))
group(V, "RemoveInvisibleMember", 181,
  ("invisible_removed", "exactly invisible members are removed", lambda u: ret(u) == has(u, "IsInvisibleMember"), "IsInvisibleMember(decl", "!IsInvisibleMember(decl", "lambda1"),
  ("invisible_no_decl", "a member without a declaration is kept", keep, "?? false", "?? true", "lambda0"))
group(V, "IsInvisibleMember", 169,
  ("private_invisible", "private members are invisible", lambda u: Implies(has(u, "TestAttr", None, "Attribute.PRIVATE"), ret(u)), "return true", "return false"),
  ("protected_visible", "protected members stay visible", lambda u: Implies(And(Not(has(u, "TestAttr", None, "Attribute.PRIVATE")), has(u, "TestAttr", None, "Attribute.PROTECTED")), Not(ret(u))), "&& !member.TestAttr(Attribute.PROTECTED)", "|| !member.TestAttr(Attribute.PROTECTED)"))
group(V, "IsCompatibleAccessLevel", 18,
  ("access_rank", "a source level may not exceed the target level", lambda u: ret(u) == (u.val("AccessRank", "p_srcLevel") <= u.val("AccessRank", "p_targetLevel")), "<=", "<"))
group(V, "IsAccessible", 22,
  ("access_invalid_ty", "an invalid type raises no access error", lambda u: Implies(Not(has(u, "IsTyCorrect")), T(u.item(1))), "(None, true)", "(None, false)"))
group(V, "IsAccessible", 31,
  ("access_type_arg", "an inaccessible type argument is reported", lambda u: Implies(Not(T(part(u.val("IsAccessible"), 1))), u.kind == 1), "if (!accessible)", "if (accessible)", "for0"))

G = "generic_constraints"
group(G, "AddConstraint", 281,
  ("bound_found", "a matching upper bound is remembered", lambda u: Implies(u.kind == 3, T(u.state[0])), "foundUpperBound = true", "foundUpperBound = false", "for0"))
group(G, "AddConstraintEntry", 102,
  ("bounds_cloned", "constraint bounds are cloned before being added", lambda u: And(u.did("add"), u.before("CloneTyVarBounds", "add")), "CloneTyVarBounds(entry.bounds)", "entry.bounds"))
group(G, "CollectGenericTyArgs", 106,
  ("tyvar_used", "only possibly used type variables are collected", lambda u: Implies(u.did("Add"), opt(u, "Get")), ".isSome()", ".isNone()"),
  ("tyvar_nested", "nested type arguments are visited", lambda u: u.did("CollectGenericTyArgs", const("item")), "CollectGenericTyArgs(arg, mayUsedTyVars, out)", "()", "for0"))

R = "parser_recovery"
seeing = lambda u, k: has(u, "Seeing", "TokenKind." + k)
group(R, "Parser.Skip", 307,
  ("skip_result", "Skip reports whether the token was there", lambda u: ret(u) == has(u, "Seeing"), "if (Seeing(kind))", "if (!Seeing(kind))"),
  ("skip_consumes", "Skip consumes exactly on success", lambda u: ret(u) == u.did("Next"), "Next()", "()"))
group(R, "Parser.SkipNLOrSemi", 363,
  ("skipnl_restored", "the newline mode is restored", lambda u: u.final("skipNL") == u.entry("skipNL"), "skipNL = oldSkip", "skipNL = false"))
group(R, "Parser.MakeInvalid", 356,
  ("invalid_marked", "an invalid node is marked broken", lambda u: u.did("EnableAttr", None, const("Attribute.IS_BROKEN")), "node.EnableAttr(Attribute.IS_BROKEN)", "()"))
group(R, "Parser.SkipPairedBrackets", 136,
  ("paren_pair", "( is skipped to )", lambda u: Implies(seeing(u, "LPAREN"), u.did("ConsumeUntil", const("TokenKind.RPAREN"))), "TokenKind.RPAREN", "TokenKind.RCURL"),
  ("curl_pair", "{ is skipped to }", lambda u: Implies(And(Not(seeing(u, "LPAREN")), seeing(u, "LCURL")), u.did("ConsumeUntil", const("TokenKind.RCURL"))), "TokenKind.RCURL", "TokenKind.RPAREN"),
  ("bracket_open", "the opening bracket is consumed first", lambda u: u.before("Next", "ConsumeUntil"), "Next()", "()"))
group(R, "Parser.ConsumeUntil", 192,
  ("until_mode", "newline skipping is on afterwards", lambda u: u.final("skipNL") == 1, "skipNL = true", "skipNL = false"),
  ("until_target", "the target is consumed only on request", lambda u: u.did("Next") == T(const("p_targetTokenConsumed")), "if (targetTokenConsumed)", "if (!targetTokenConsumed)"))
group(R, "Parser.SpreadAttrAndConsume", 260,
  ("broken_spreads", "brokenness spreads to the target", lambda u: u.did("EnableAttr") == has(u, "TestAttr"), "if (source.TestAttr", "if (!source.TestAttr"),
  ("broken_recovers", "a broken node triggers recovery", lambda u: u.did("EnableAttr") == u.did("TryConsumeUntilAny"), "TryConsumeUntilAny(kinds)", "()"))
group(R, "Parser.TryConsumeUntilAny", 237,
  ("lookahead_found", "recovery succeeds when a token is in the window", lambda u: ret(u) == (u.val("loop0.location") >= 0), "location < 0", "location <= 0"))
group(R, "Parser.ConsumeUntilDecl", 153,
  ("decl_end", "recovery never steps past END", lambda u: Implies(u.kind == 0, Not(seeing(u, "END"))), "if (Seeing(TokenKind.END))", "if (!Seeing(TokenKind.END))", "while0"),
  ("decl_progress", "each recovery step consumes a token", lambda u: Implies(u.kind == 0, u.did("Next")), "Next()", "()", "while0"))
group(R, "Parser.ConsumeUntilDeclOrNL", 302,
  ("declnl_mode", "newline skipping is on afterwards", lambda u: u.final("skipNL") == 1, "skipNL = true", "skipNL = false"))
group(R, "Parser.RecoverWasmJsArguments", 151,
  ("wasmjs_close", "wasm-js recovery ends at the closing token", lambda u: u.did("Skip", const("p_close")), "return Skip(close)", "return Seeing(close)"))
