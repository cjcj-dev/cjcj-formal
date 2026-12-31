; ModuleID = 'abi.bc'
source_filename = "0-default"
target datalayout = "e-m:e-p270:32:32-p271:32:32-p272:64:64-i64:64-i128:128-f80:128-n8:16:32:64-S128"
target triple = "x86_64-unknown-linux-gnu"

%TypeInfo = type { ptr, i8, i8, i16, i32, ptr, i32, i8, i8, i16, ptr, ptr, ptr, ptr, ptr, ptr, ptr, ptr }
%"record.default:Misaligned" = type <{ i8, i64 }>
%"record.default:Duo" = type { i64, i64 }
%"ObjLayout.default:Node" = type { i64, ptr addrspace(1) }
%"enum.default:Maybe" = type { i1, i64 }
%"ObjLayout.default:Maybe:0" = type { i1, i64 }
%Bool.Type = type { i1 }
%UInt64.Type = type { i64 }
%"ObjLayout.default:Maybe:1" = type { i1, i64 }
%"record.default:Mixed" = type { double, i32 }
%"ObjLayout.default:MyErr" = type { %"record.std.core:String", ptr addrspace(1), %"record.std.core:Array<T>", ptr addrspace(1) }
%"record.std.core:String" = type { ptr addrspace(1), i32, i32 }
%"record.std.core:Array<T>" = type { ptr addrspace(1), i64, i64 }
%"record.default:Small" = type { i8, i8, i8 }
%"record.default:Triple" = type { double, double, double }
%"enum.default:Payload" = type { [13 x i8] }
%"ObjLayout.default:Payload:0" = type { i32, i8, i64 }
%Int32.Type = type { i32 }
%UInt8.Type = type { i8 }
%Int64.Type = type { i64 }
%"ObjLayout.default:Payload:1" = type { i32, i32 }
%UInt32.Type = type { i32 }
%"ObjLayout.default:Payload:2" = type { i32 }
%"record.default:BigAlign" = type { i8, [15 x i8] }
%TypeTemplate = type { ptr, i8, i8, i16, i16, ptr, ptr, ptr, ptr, ptr, i16 }
%Unit.Type = type {}
%"ObjLayout.std.core:Object" = type {}
%"ObjLayout.std.core:Exception" = type { %"record.std.core:String", ptr addrspace(1), %"record.std.core:Array<T>", ptr addrspace(1) }
%"ObjLayout.std.core:StringBuilder" = type { %"record.std.core:Array<T>", i64 }
%"Tuple<UInt8,UInt64>" = type { i8, i64 }
%ArrayLayout.Int64 = type { %ArrayBase, [0 x i64] }
%ArrayBase = type { i64 }
%"ObjLayout.std.core:IllegalArgumentException" = type { %"record.std.core:String", ptr addrspace(1), %"record.std.core:Array<T>", ptr addrspace(1) }
%"ObjLayout.std.core:OutOfMemoryError" = type { %"record.std.core:String", ptr addrspace(1), %"record.std.core:Array<T>" }
%"ObjLayout.std.core:Error" = type { %"record.std.core:String", ptr addrspace(1), %"record.std.core:Array<T>" }
%ExtensionDef = type { i32, i8, i8, i16, ptr, ptr, ptr, ptr }
%"ObjLayout.std.core:ToString" = type {}
%ArrayLayout.UInt8 = type { %ArrayBase, [0 x i8] }
%Float64.Type = type { double }
%ArrayLayout.UInt64 = type { %ArrayBase, [0 x i64] }
%enum.OptionLike.Ref = type { ptr addrspace(1), [0 x i8] }
%ext_class_type_ver_1 = type { ptr, i16, i32, i8 }
%VArray.0a = type { [0 x i8] }
%Int8.Type = type { i8 }
%ArrayLayout.refArray = type { %ArrayBase, [0 x ptr addrspace(1)] }
%"ObjLayout.std.core:StackTraceElement" = type { %"record.std.core:String", %"record.std.core:String", %"record.std.core:String", i64 }
%"Tuple<Int64,Int64>" = type { i64, i64 }
%"record.std.core:Range<Int64>" = type { i64, i64, i64, i1, i1, i1 }
%"Tuple<Int64,Int64,Int64>" = type { i64, i64, i64 }
%struct.macro.reset.v2 = type { ptr, ptr }

$Unit.Val = comdat any

$"std.core:Array<Int64>.ti" = comdat any

$"RawArray<Int64>.ti" = comdat any

$"RawArray<UInt8>.ti" = comdat any

$"RawArray<UInt64>.ti" = comdat any

$"std.core:Array<std.core:StackTraceElement>.ti" = comdat any

$"std.core:Option<std.core:Exception>.ti" = comdat any

$"VArray<Int8,0>.ti" = comdat any

$"RawArray<std.core:StackTraceElement>.ti" = comdat any

$"std.core:Option<default:Node>.ti" = comdat any

@"default:Misaligned.ti" = global %TypeInfo { ptr @"default:Misaligned.name", i8 22, i8 0, i16 2, i32 9, ptr null, i32 0, i8 1, i8 0, i16 -32768, ptr @"default:Misaligned.ti.offsets", ptr null, ptr null, ptr @"default:Misaligned.ti.fields", ptr null, ptr null, ptr null, ptr null }, !RelatedType !0, !Reflection !1 #0
@"default:Duo.ti" = global %TypeInfo { ptr @"default:Duo.name", i8 22, i8 0, i16 2, i32 16, ptr null, i32 0, i8 8, i8 0, i16 -32768, ptr @"default:Duo.ti.offsets", ptr null, ptr null, ptr @"default:Duo.ti.fields", ptr null, ptr null, ptr null, ptr null }, !RelatedType !10, !Reflection !11 #0
@"default:Node.ti" = global %TypeInfo { ptr @"default:Node.name", i8 -128, i8 0, i16 2, i32 16, ptr null, i32 0, i8 8, i8 0, i16 -32766, ptr @"default:Node.ti.offsets", ptr null, ptr null, ptr @"default:Node.ti.fields", ptr @"std.core:Object.ti", ptr @NonExternalExtensionDefs, ptr inttoptr (i64 -9223372036854775808 to ptr), ptr null }, !RelatedType !14, !Reflection !15 #1
@"default:Maybe.ti" = global %TypeInfo { ptr @"default:Maybe.name", i8 23, i8 0, i16 2, i32 16, ptr null, i32 0, i8 8, i8 0, i16 -32768, ptr @"default:Maybe.ti.offsets", ptr null, ptr null, ptr @"default:Maybe.ti.fields", ptr null, ptr null, ptr null, ptr null }, !RelatedType !19, !Reflection !20 #0
@"default:Maybe:0.ti" = global %TypeInfo { ptr @"default:Maybe:0.name", i8 -124, i8 0, i16 2, i32 16, ptr null, i32 0, i8 8, i8 0, i16 -32768, ptr @"default:Maybe:0.ti.offsets", ptr null, ptr null, ptr @"default:Maybe:0.ti.fields", ptr @"default:Maybe.ti", ptr null, ptr null, ptr null }, !RelatedType !26, !Reflection !27 #2
@"default:Maybe:0.ti.offsets" = private unnamed_addr constant [2 x i32] [i32 0, i32 8] #3
@"default:Maybe:0.name" = private unnamed_addr constant [16 x i8] c"default:Maybe:0\00", align 1 #4
@Bool.ti = external global %TypeInfo, !RelatedType !29 #0
@UInt64.ti = external global %TypeInfo, !RelatedType !30 #0
@"default:Maybe:0.ti.fields" = private unnamed_addr constant [2 x ptr] [ptr @Bool.ti, ptr @UInt64.ti] #5
@"default:Maybe:1.ti" = global %TypeInfo { ptr @"default:Maybe:1.name", i8 -124, i8 0, i16 2, i32 16, ptr null, i32 0, i8 8, i8 0, i16 -32768, ptr @"default:Maybe:1.ti.offsets", ptr null, ptr null, ptr @"default:Maybe:1.ti.fields", ptr @"default:Maybe.ti", ptr null, ptr null, ptr null }, !RelatedType !31, !Reflection !27 #2
@"default:Maybe:1.ti.offsets" = private unnamed_addr constant [2 x i32] [i32 0, i32 8] #3
@"default:Maybe:1.name" = private unnamed_addr constant [16 x i8] c"default:Maybe:1\00", align 1 #4
@"default:Maybe:1.ti.fields" = private unnamed_addr constant [2 x ptr] [ptr @Bool.ti, ptr @UInt64.ti] #5
@"default:Mixed.ti" = global %TypeInfo { ptr @"default:Mixed.name", i8 22, i8 0, i16 2, i32 16, ptr null, i32 0, i8 8, i8 0, i16 -32768, ptr @"default:Mixed.ti.offsets", ptr null, ptr null, ptr @"default:Mixed.ti.fields", ptr null, ptr null, ptr null, ptr null }, !RelatedType !32, !Reflection !33 #0
@"default:MyErr.ti" = global %TypeInfo { ptr @"default:MyErr.name", i8 -128, i8 0, i16 4, i32 56, ptr null, i32 0, i8 8, i8 0, i16 -32765, ptr @"default:MyErr.ti.offsets", ptr null, ptr null, ptr @"default:MyErr.ti.fields", ptr @"std.core:Exception.ti", ptr getelementptr inbounds ([7 x ptr], ptr @NonExternalExtensionDefs, i32 0, i32 2), ptr inttoptr (i64 -9223372036854775807 to ptr), ptr null }, !RelatedType !36, !Reflection !37 #1
@"default:Small.ti" = global %TypeInfo { ptr @"default:Small.name", i8 22, i8 0, i16 3, i32 3, ptr null, i32 0, i8 1, i8 0, i16 -32768, ptr @"default:Small.ti.offsets", ptr null, ptr null, ptr @"default:Small.ti.fields", ptr null, ptr null, ptr null, ptr null }, !RelatedType !38, !Reflection !39 #0
@"default:Triple.ti" = global %TypeInfo { ptr @"default:Triple.name", i8 22, i8 0, i16 3, i32 24, ptr null, i32 0, i8 8, i8 0, i16 -32768, ptr @"default:Triple.ti.offsets", ptr null, ptr null, ptr @"default:Triple.ti.fields", ptr null, ptr null, ptr null, ptr null }, !RelatedType !44, !Reflection !45 #0
@"default:Payload.ti" = global %TypeInfo { ptr @"default:Payload.name", i8 23, i8 0, i16 0, i32 13, ptr null, i32 0, i8 1, i8 0, i16 -32768, ptr null, ptr null, ptr null, ptr null, ptr null, ptr null, ptr null, ptr null }, !RelatedType !48, !Reflection !49 #0
@"default:Payload:0.ti" = global %TypeInfo { ptr @"default:Payload:0.name", i8 -124, i8 0, i16 3, i32 0, ptr null, i32 0, i8 1, i8 0, i16 -32768, ptr @"default:Payload:0.ti.offsets", ptr null, ptr null, ptr @"default:Payload:0.ti.fields", ptr @"default:Payload.ti", ptr null, ptr null, ptr null }, !RelatedType !56, !Reflection !27 #2
@"default:Payload:0.ti.offsets" = private unnamed_addr constant [3 x i32] [i32 0, i32 4, i32 5] #3
@"default:Payload:0.name" = private unnamed_addr constant [18 x i8] c"default:Payload:0\00", align 1 #4
@Int32.ti = external global %TypeInfo, !RelatedType !57 #0
@UInt8.ti = external global %TypeInfo, !RelatedType !58 #0
@Int64.ti = external global %TypeInfo, !RelatedType !59 #0
@"default:Payload:0.ti.fields" = private unnamed_addr constant [3 x ptr] [ptr @Int32.ti, ptr @UInt8.ti, ptr @Int64.ti] #5
@"default:Payload:1.ti" = global %TypeInfo { ptr @"default:Payload:1.name", i8 -124, i8 0, i16 2, i32 0, ptr null, i32 0, i8 1, i8 0, i16 -32768, ptr @"default:Payload:1.ti.offsets", ptr null, ptr null, ptr @"default:Payload:1.ti.fields", ptr @"default:Payload.ti", ptr null, ptr null, ptr null }, !RelatedType !60, !Reflection !27 #2
@"default:Payload:1.ti.offsets" = private unnamed_addr constant [2 x i32] [i32 0, i32 4] #3
@"default:Payload:1.name" = private unnamed_addr constant [18 x i8] c"default:Payload:1\00", align 1 #4
@UInt32.ti = external global %TypeInfo, !RelatedType !61 #0
@"default:Payload:1.ti.fields" = private unnamed_addr constant [2 x ptr] [ptr @Int32.ti, ptr @UInt32.ti] #5
@"default:Payload:2.ti" = global %TypeInfo { ptr @"default:Payload:2.name", i8 -124, i8 0, i16 1, i32 0, ptr null, i32 0, i8 1, i8 0, i16 -32768, ptr @"default:Payload:2.ti.offsets", ptr null, ptr null, ptr @"default:Payload:2.ti.fields", ptr @"default:Payload.ti", ptr null, ptr null, ptr null }, !RelatedType !62, !Reflection !27 #2
@"default:Payload:2.ti.offsets" = private unnamed_addr constant [1 x i32] zeroinitializer #3
@"default:Payload:2.name" = private unnamed_addr constant [18 x i8] c"default:Payload:2\00", align 1 #4
@"default:Payload:2.ti.fields" = private unnamed_addr constant [1 x ptr] [ptr @Int32.ti] #5
@"default:BigAlign.ti" = global %TypeInfo { ptr @"default:BigAlign.name", i8 22, i8 0, i16 1, i32 16, ptr null, i32 0, i8 16, i8 0, i16 -32768, ptr @"default:BigAlign.ti.offsets", ptr null, ptr null, ptr @"default:BigAlign.ti.fields", ptr null, ptr null, ptr null, ptr null }, !RelatedType !63, !Reflection !64 #0
@"std.core:Option.tt" = external global %TypeTemplate
@"$has_applied_pkg_init_func" = internal global i1 false, align 8, !GlobalVarType !68 #6
@has_invoked_pkg_init_literal = internal global i1 false, align 8, !GlobalVarType !68 #6
@Unit.Val = weak_odr hidden global %Unit.Type undef, comdat #6
@"std.core:Object.ti" = external global %TypeInfo, !RelatedType !69 #0
@"$const_cjstring.7wrqXNUnPzv" = private constant %"record.std.core:String" { ptr addrspace(1) null, i32 0, i32 3 } #7
@.cjstring.backing = private global ptr addrspace(1) null #6
@"$const_cjstring.ciQh56PO1Hn" = private constant %"record.std.core:String" { ptr addrspace(1) null, i32 7, i32 3 } #7
@"std.core:Exception.ti" = external global %TypeInfo, !RelatedType !70 #0
@"std.core:Array<Int64>.ti" = linkonce_odr hidden global %TypeInfo { ptr @"std.core:Array<Int64>.name", i8 22, i8 0, i16 3, i32 24, ptr null, i32 0, i8 8, i8 1, i16 -32768, ptr @"std.core:Array<Int64>.ti.offsets", ptr @"std.core:Array.tt", ptr @"std.core:Array<Int64>.ti.typeArgs", ptr @"std.core:Array<Int64>.ti.fields", ptr null, ptr null, ptr null, ptr null }, comdat, !RelatedType !71 #0
@"std.core:StringBuilder.ti" = external global %TypeInfo, !RelatedType !72 #2
@"$const_cjstring.63Yt-G6OULI" = private constant %"record.std.core:String" { ptr addrspace(1) null, i32 10, i32 8 } #7
@"$const_cjstring.3AJSwyGqkgc" = private constant %"record.std.core:String" { ptr addrspace(1) null, i32 108, i32 8 } #7
@"$const_cjstring.9tjeU0W7ECu" = private constant %"record.std.core:String" { ptr addrspace(1) null, i32 116, i32 5 } #7
@"$const_cjstring.aKfb34q1PcX" = private constant %"record.std.core:String" { ptr addrspace(1) null, i32 102, i32 6 } #7
@"$const_cjstring.5Fu3geEjStY" = private constant %"record.std.core:String" { ptr addrspace(1) null, i32 3, i32 4 } #7
@"$const_tuple.Q0fvMJ2Vs+" = private unnamed_addr constant %"Tuple<UInt8,UInt64>" { i8 1, i64 2 }, align 8
@"RawArray<Int64>.ti" = linkonce_odr hidden global %TypeInfo { ptr @"RawArray<Int64>.name", i8 -126, i8 0, i16 0, i32 8, ptr null, i32 0, i8 1, i8 0, i16 -32768, ptr null, ptr @RawArray.tt, ptr null, ptr null, ptr @Int64.ti, ptr null, ptr null, ptr null }, comdat, !RelatedType !73 #0
@"$const_cjstring.c-J6RJj+YQj" = private constant %"record.std.core:String" { ptr addrspace(1) null, i32 60, i32 16 } #7
@"$const_cjstring.6L74QkhzLlH" = private constant %"record.std.core:String" { ptr addrspace(1) null, i32 18, i32 42 } #7
@"std.core:IllegalArgumentException.ti" = external global %TypeInfo, !RelatedType !74 #0
@cj.sdk.version = private global [27 x i8] c"1.2.0-alpha.20260721165458\00", align 1
@"std.core:OutOfMemoryError.ti" = external global %TypeInfo, !RelatedType !75 #2
@"$const_cjstring.eOeYIhisqu" = private constant %"record.std.core:String" { ptr addrspace(1) null, i32 76, i32 26 } #7
@"$const_cjstring.5CeEPuGykeB" = private constant %"record.std.core:String" { ptr addrspace(1) null, i32 121, i32 17 } #7
@"std.core:Error.ti" = external global %TypeInfo, !RelatedType !76 #0
@.macro.reset.v2.failure = private unnamed_addr constant [61 x i8] c"reportResetFailureV1 status=-1; original details unavailable\00", align 1
@.macro.reset.v2.failure.1 = private unnamed_addr constant [61 x i8] c"reportResetFailureV1 status=-2; original details unavailable\00", align 1
@.macro.reset.v2.failure.2 = private unnamed_addr constant [61 x i8] c"reportResetFailureV1 status=-3; original details unavailable\00", align 1
@.macro.reset.v2.failure.3 = private unnamed_addr constant [61 x i8] c"reportResetFailureV1 status=-4; original details unavailable\00", align 1
@.macro.reset.v2.failure.4 = private unnamed_addr constant [61 x i8] c"reportResetFailureV1 status=-5; original details unavailable\00", align 1
@.macro.reset.v2.failure.5 = private unnamed_addr constant [99 x i8] c"reportResetFailureV1 returned a status outside its declared contract; original details unavailable\00", align 1
@.macro.reset.v2.failure.6 = private unnamed_addr constant [74 x i8] c"reportResetFailureV1 threw before returning; original details unavailable\00", align 1
@"default:Node_ed_std.core:Object" = private global %ExtensionDef { i32 0, i8 1, i8 -127, i16 0, ptr @"default:Node.ti", ptr @"std.core:Object.ti", ptr null, ptr null }, !inheritedType !77 #8
@"default:Node_ed_default:Node" = private global %ExtensionDef { i32 0, i8 1, i8 7, i16 0, ptr @"default:Node.ti", ptr @"default:Node.ti", ptr null, ptr null }, !inheritedType !78 #8
@"default:MyErr_ed_std.core:Object" = private global %ExtensionDef { i32 0, i8 1, i8 1, i16 0, ptr @"default:MyErr.ti", ptr @"std.core:Object.ti", ptr null, ptr null }, !inheritedType !77 #8
@"default:MyErr_ed_std.core:Exception.ft" = private global [4 x ptr] [ptr @_CNat9Exception12getClassNameHv, ptr @_CNat9Exception7messagepgHv, ptr inttoptr (i64 1 to ptr), ptr inttoptr (i64 1 to ptr)] #9
@"default:MyErr_ed_std.core:Exception" = private global %ExtensionDef { i32 0, i8 1, i8 -127, i16 2, ptr @"default:MyErr.ti", ptr @"std.core:Exception.ti", ptr null, ptr @"default:MyErr_ed_std.core:Exception.ft" }, !inheritedType !79 #8
@"default:MyErr_ed_default:MyErr" = private global %ExtensionDef { i32 0, i8 1, i8 7, i16 0, ptr @"default:MyErr.ti", ptr @"default:MyErr.ti", ptr null, ptr null }, !inheritedType !80 #8
@"std.core:ToString.ti" = external global %TypeInfo, !RelatedType !81 #0
@"default:MyErr_ed_std.core:ToString.ft" = private global [4 x ptr] [ptr @_CNat9Exception8toStringHv, ptr @_CNat8ToString8toStringHWlEv, ptr inttoptr (i64 1 to ptr), ptr inttoptr (i64 1 to ptr)] #9
@"default:MyErr_ed_std.core:ToString" = private global %ExtensionDef { i32 0, i8 1, i8 1, i16 2, ptr @"default:MyErr.ti", ptr @"std.core:ToString.ti", ptr null, ptr @"default:MyErr_ed_std.core:ToString.ft" }, !inheritedType !82 #8
@NonExternalExtensionDefs = private global [7 x ptr] [ptr @"default:Node_ed_std.core:Object", ptr @"default:Node_ed_default:Node", ptr @"default:MyErr_ed_std.core:Object", ptr @"default:MyErr_ed_std.core:Exception", ptr @"default:MyErr_ed_default:MyErr", ptr @"default:MyErr_ed_std.core:ToString", ptr null] #10
@"$const_cjstring_data.enR9X8-wI2r" = private unnamed_addr constant [138 x i8] c"subboomaddMTX sum=Invalid argument 'step': must be non-zero.Divided by zero!An exception has occurred: deep= caught= abs=    Out of memory"
@"RawArray<UInt8>.ti" = linkonce_odr hidden global %TypeInfo { ptr @"RawArray<UInt8>.name", i8 -126, i8 0, i16 0, i32 1, ptr null, i32 0, i8 1, i8 0, i16 -32768, ptr null, ptr @RawArray.tt, ptr null, ptr null, ptr @UInt8.ti, ptr null, ptr null, ptr null }, comdat, !RelatedType !83 #0
@"RawArray<UInt8>.name" = private unnamed_addr constant [16 x i8] c"RawArray<UInt8>\00", align 1 #4
@RawArray.tt = external global %TypeTemplate
@"RawArray<Int64>.name" = private unnamed_addr constant [16 x i8] c"RawArray<Int64>\00", align 1 #4
@"std.core:Array<Int64>.name" = private unnamed_addr constant [22 x i8] c"std.core:Array<Int64>\00", align 1 #4
@"std.core:Array<Int64>.ti.fields" = private unnamed_addr constant [3 x ptr] [ptr @"RawArray<Int64>.ti", ptr @Int64.ti, ptr @Int64.ti] #5
@"std.core:Array<Int64>.ti.offsets" = private constant [3 x i32] [i32 0, i32 8, i32 16] #3
@"std.core:Array<Int64>.ti.typeArgs" = private unnamed_addr constant [1 x ptr] [ptr @Int64.ti] #11
@"std.core:Array.tt" = external global %TypeTemplate
@"default:BigAlign.name" = private unnamed_addr constant [17 x i8] c"default:BigAlign\00", align 1 #4
@"default:BigAlign.ti.fields" = private unnamed_addr constant [1 x ptr] [ptr @UInt8.ti] #5
@"default:BigAlign.ti.offsets" = private constant [1 x i32] zeroinitializer #3
@"default:Payload.name" = private unnamed_addr constant [16 x i8] c"default:Payload\00", align 1 #4
@"default:Triple.name" = private unnamed_addr constant [15 x i8] c"default:Triple\00", align 1 #4
@Float64.ti = external global %TypeInfo, !RelatedType !84 #0
@"default:Triple.ti.fields" = private unnamed_addr constant [3 x ptr] [ptr @Float64.ti, ptr @Float64.ti, ptr @Float64.ti] #5
@"default:Triple.ti.offsets" = private constant [3 x i32] [i32 0, i32 8, i32 16] #3
@"default:Small.name" = private unnamed_addr constant [14 x i8] c"default:Small\00", align 1 #4
@"default:Small.ti.fields" = private unnamed_addr constant [3 x ptr] [ptr @UInt8.ti, ptr @UInt8.ti, ptr @UInt8.ti] #5
@"default:Small.ti.offsets" = private constant [3 x i32] [i32 0, i32 1, i32 2] #3
@"default:MyErr.name" = private unnamed_addr constant [14 x i8] c"default:MyErr\00", align 1 #4
@"std.core:String.ti" = external global %TypeInfo, !RelatedType !85 #0
@"RawArray<UInt64>.ti" = linkonce_odr hidden global %TypeInfo { ptr @"RawArray<UInt64>.name", i8 -126, i8 0, i16 0, i32 8, ptr null, i32 0, i8 1, i8 0, i16 -32768, ptr null, ptr @RawArray.tt, ptr null, ptr null, ptr @UInt64.ti, ptr null, ptr null, ptr null }, comdat, !RelatedType !86 #0
@"std.core:Array<std.core:StackTraceElement>.ti" = linkonce_odr hidden global %TypeInfo { ptr @"std.core:Array<std.core:StackTraceElement>.name", i8 22, i8 0, i16 3, i32 24, ptr null, i32 0, i8 8, i8 1, i16 -32768, ptr @"std.core:Array<std.core:StackTraceElement>.ti.offsets", ptr @"std.core:Array.tt", ptr @"std.core:Array<std.core:StackTraceElement>.ti.typeArgs", ptr @"std.core:Array<std.core:StackTraceElement>.ti.fields", ptr null, ptr null, ptr null, ptr null }, comdat, !RelatedType !71 #0
@"std.core:Option<std.core:Exception>.ti" = linkonce_odr hidden global %TypeInfo { ptr @"std.core:Option<std.core:Exception>.name", i8 23, i8 0, i16 2, i32 8, ptr null, i32 0, i8 8, i8 1, i16 -32768, ptr @"std.core:Option<std.core:Exception>.ti.offsets", ptr @"std.core:Option.tt", ptr @"std.core:Option<std.core:Exception>.ti.typeArgs", ptr @"std.core:Option<std.core:Exception>.ti.fields", ptr null, ptr null, ptr null, ptr null }, comdat, !RelatedType !87 #0
@"default:MyErr.ti.fields" = private unnamed_addr constant [4 x ptr] [ptr @"std.core:String.ti", ptr @"RawArray<UInt64>.ti", ptr @"std.core:Array<std.core:StackTraceElement>.ti", ptr @"std.core:Option<std.core:Exception>.ti"] #5
@"default:MyErr.ti.offsets" = private constant [4 x i32] [i32 0, i32 16, i32 24, i32 48] #3
@"ext_default:MyErr.ti" = private unnamed_addr constant %ext_class_type_ver_1 { ptr @"default:MyErr.ti", i16 1, i32 24, i8 1 } #12
@"std.core:Option<std.core:Exception>.name" = private unnamed_addr constant [36 x i8] c"std.core:Option<std.core:Exception>\00", align 1 #4
@"VArray<Int8,0>.ti" = linkonce_odr hidden global %TypeInfo { ptr @"VArray<Int8,0>.name", i8 20, i8 0, i16 0, i32 0, ptr null, i32 0, i8 1, i8 0, i16 -32768, ptr null, ptr @VArray.tt, ptr null, ptr null, ptr @Int8.ti, ptr null, ptr null, ptr null }, comdat, !RelatedType !88 #0
@"std.core:Option<std.core:Exception>.ti.fields" = private unnamed_addr constant [2 x ptr] [ptr @"VArray<Int8,0>.ti", ptr @"std.core:Exception.ti"] #5
@"std.core:Option<std.core:Exception>.ti.offsets" = private constant [2 x i32] [i32 0, i32 8] #3
@"std.core:Option<std.core:Exception>.ti.typeArgs" = private unnamed_addr constant [1 x ptr] [ptr @"std.core:Exception.ti"] #11
@"VArray<Int8,0>.name" = private unnamed_addr constant [15 x i8] c"VArray<Int8,0>\00", align 1 #4
@Int8.ti = external global %TypeInfo, !RelatedType !89 #0
@VArray.tt = external global %TypeTemplate
@"std.core:Array<std.core:StackTraceElement>.name" = private unnamed_addr constant [43 x i8] c"std.core:Array<std.core:StackTraceElement>\00", align 1 #4
@"RawArray<std.core:StackTraceElement>.ti" = linkonce_odr hidden global %TypeInfo { ptr @"RawArray<std.core:StackTraceElement>.name", i8 -126, i8 0, i16 0, i32 56, ptr null, i32 0, i8 1, i8 0, i16 -32768, ptr null, ptr @RawArray.tt, ptr null, ptr null, ptr @"std.core:StackTraceElement.ti", ptr null, ptr null, ptr null }, comdat, !RelatedType !90 #0
@"std.core:Array<std.core:StackTraceElement>.ti.fields" = private unnamed_addr constant [3 x ptr] [ptr @"RawArray<std.core:StackTraceElement>.ti", ptr @Int64.ti, ptr @Int64.ti] #5
@"std.core:Array<std.core:StackTraceElement>.ti.offsets" = private constant [3 x i32] [i32 0, i32 8, i32 16] #3
@"std.core:StackTraceElement.ti" = external global %TypeInfo, !RelatedType !91 #0
@"std.core:Array<std.core:StackTraceElement>.ti.typeArgs" = private unnamed_addr constant [1 x ptr] [ptr @"std.core:StackTraceElement.ti"] #11
@"RawArray<std.core:StackTraceElement>.name" = private unnamed_addr constant [37 x i8] c"RawArray<std.core:StackTraceElement>\00", align 1 #4
@"RawArray<UInt64>.name" = private unnamed_addr constant [17 x i8] c"RawArray<UInt64>\00", align 1 #4
@"default:Mixed.name" = private unnamed_addr constant [14 x i8] c"default:Mixed\00", align 1 #4
@"default:Mixed.ti.fields" = private unnamed_addr constant [2 x ptr] [ptr @Float64.ti, ptr @Int32.ti] #5
@"default:Mixed.ti.offsets" = private constant [2 x i32] [i32 0, i32 8] #3
@"default:Maybe.name" = private unnamed_addr constant [14 x i8] c"default:Maybe\00", align 1 #4
@"default:Maybe.ti.fields" = private unnamed_addr constant [2 x ptr] [ptr @Bool.ti, ptr @UInt64.ti] #5
@"default:Maybe.ti.offsets" = private constant [2 x i32] [i32 0, i32 8] #3
@"default:Node.name" = private unnamed_addr constant [13 x i8] c"default:Node\00", align 1 #4
@"std.core:Option<default:Node>.ti" = linkonce_odr hidden global %TypeInfo { ptr @"std.core:Option<default:Node>.name", i8 23, i8 0, i16 2, i32 8, ptr null, i32 0, i8 8, i8 1, i16 -32768, ptr @"std.core:Option<default:Node>.ti.offsets", ptr @"std.core:Option.tt", ptr @"std.core:Option<default:Node>.ti.typeArgs", ptr @"std.core:Option<default:Node>.ti.fields", ptr null, ptr null, ptr null, ptr null }, comdat, !RelatedType !87 #0
@"default:Node.ti.fields" = private unnamed_addr constant [2 x ptr] [ptr @Int64.ti, ptr @"std.core:Option<default:Node>.ti"] #5
@"default:Node.ti.offsets" = private constant [2 x i32] [i32 0, i32 8] #3
@"ext_default:Node.ti" = private unnamed_addr constant %ext_class_type_ver_1 { ptr @"default:Node.ti", i16 1, i32 24, i8 1 } #12
@"std.core:Option<default:Node>.name" = private unnamed_addr constant [30 x i8] c"std.core:Option<default:Node>\00", align 1 #4
@"std.core:Option<default:Node>.ti.fields" = private unnamed_addr constant [2 x ptr] [ptr @"VArray<Int8,0>.ti", ptr @"default:Node.ti"] #5
@"std.core:Option<default:Node>.ti.offsets" = private constant [2 x i32] [i32 0, i32 8] #3
@"std.core:Option<default:Node>.ti.typeArgs" = private unnamed_addr constant [1 x ptr] [ptr @"default:Node.ti"] #11
@"default:Duo.name" = private unnamed_addr constant [12 x i8] c"default:Duo\00", align 1 #4
@"default:Duo.ti.fields" = private unnamed_addr constant [2 x ptr] [ptr @Int64.ti, ptr @Int64.ti] #5
@"default:Duo.ti.offsets" = private constant [2 x i32] [i32 0, i32 8] #3
@"default:Misaligned.name" = private unnamed_addr constant [19 x i8] c"default:Misaligned\00", align 1 #4
@"default:Misaligned.ti.fields" = private unnamed_addr constant [2 x ptr] [ptr @UInt8.ti, ptr @UInt64.ti] #5
@"default:Misaligned.ti.offsets" = private constant [2 x i32] [i32 0, i32 1] #3
@Unit.ti = external global %TypeInfo, !RelatedType !92 #0
@StaticGenericTIs = private global [14 x ptr] [ptr @"RawArray<Int64>.ti", ptr @"RawArray<UInt64>.ti", ptr @"RawArray<UInt8>.ti", ptr @"RawArray<std.core:StackTraceElement>.ti", ptr @"VArray<Int8,0>.ti", ptr @"default:Maybe:0.ti", ptr @"default:Maybe:1.ti", ptr @"default:Payload:0.ti", ptr @"default:Payload:1.ti", ptr @"default:Payload:2.ti", ptr @"std.core:Array<Int64>.ti", ptr @"std.core:Array<std.core:StackTraceElement>.ti", ptr @"std.core:Option<default:Node>.ti", ptr @"std.core:Option<std.core:Exception>.ti"] #13
@llvm.used = appending global [6 x ptr] [ptr @StaticGenericTIs, ptr @NonExternalExtensionDefs, ptr @_CGP7defaultiiHv, ptr @cj.sdk.version, ptr @"ext_default:MyErr.ti", ptr @"ext_default:Node.ti"], section "llvm.metadata"

; Function Attrs: minsize noinline optsize
define internal void @_CGP7defaultfiHv() #14 gc "cangjie" personality ptr @"__cj_personality_v0$" !dbg !135 {
bb0:
  call anyregcc void @llvm.cj.set.location(), !dbg !140
  call void @_CGPatiiHv(), !dbg !140
  ret void, !dbg !140
}

define private i32 @"__cj_personality_v0$"(...) {
entry:
  ret i32 0
}

; Function Attrs: minsize optsize
declare void @_CGPatiiHv() #15 gc "cangjie"

; Function Attrs: nounwind memory(inaccessiblemem: readwrite)
declare void @llvm.cj.set.location() #16

; Function Attrs: minsize noinline optsize
define internal void @_CGP7defaultflHv() #17 gc "cangjie" personality ptr @"__cj_personality_v0$" !dbg !141 {
bb0:
  call anyregcc void @llvm.cj.set.location(), !dbg !142
  call void @_CGPatilHv(), !dbg !142
  ret void, !dbg !142
}

; Function Attrs: minsize optsize
declare void @_CGPatilHv() #15 gc "cangjie"

; Function Attrs: minsize noinline optsize
define void @_CGP7defaultiiHv() #14 gc "cangjie" personality ptr @"__cj_personality_v0$" !dbg !143 {
bb0:
  call void @default.cjstring.materialize.0(), !dbg !144
  %0 = load i1, ptr @"$has_applied_pkg_init_func", align 8, !dbg !145
  br i1 %0, label %bb1, label %bb2, !dbg !145

bb1:                                              ; preds = %bb0
  ret void, !dbg !145

bb2:                                              ; preds = %bb0
  call void @_CGP7defaultilHv(), !dbg !144
  store i1 true, ptr @"$has_applied_pkg_init_func", align 8
  call anyregcc void @llvm.cj.set.location(), !dbg !145
  call void @_CGP7defaultfiHv(), !dbg !145
  call void @llvm.cj.pre.initialize.package(ptr null), !dbg !145
  ret void, !dbg !145
}

; Function Attrs: nounwind
declare void @llvm.cj.pre.initialize.package(ptr) #18

; Function Attrs: minsize noinline optsize
define hidden void @default.cjstring.materialize.0() #19 gc "cangjie" personality ptr @"__cj_personality_v0$" {
allocas:
  %cache.owner.token = alloca ptr, align 8
  br label %entry

entry:                                            ; preds = %allocas
  store ptr null, ptr %cache.owner.token, align 8
  %cache.begin = call i32 @CJ_MCC_PackageInitBegin(ptr @_CGP7defaultiiHv, ptr @default.cjstring.materialize.0, i32 0, ptr %cache.owner.token)
  %0 = icmp eq i32 %cache.begin, 0
  br i1 %0, label %cache.execute, label %cache.check.ready

cache.execute:                                    ; preds = %entry
  %1 = load ptr, ptr %cache.owner.token, align 8
  %rawarray = invoke noalias ptr addrspace(1) @llvm.cj.malloc.array(ptr @"RawArray<UInt8>.ti", i64 138, i64 1)
          to label %normalDest unwind label %cache.unwind

normalDest:                                       ; preds = %cache.execute
  %obj.payload = getelementptr inbounds ptr, ptr addrspace(1) %rawarray, i32 1
  %arr.idx.get.gep = getelementptr inbounds %ArrayLayout.UInt8, ptr addrspace(1) %obj.payload, i32 0, i32 1, i64 0
  call void @llvm.memcpy.p1.p0.i64(ptr addrspace(1) align 1 %arr.idx.get.gep, ptr align 1 @"$const_cjstring_data.enR9X8-wI2r", i64 138, i1 false)
  call void @llvm.cj.gcwrite.static.ref(ptr addrspace(1) %rawarray, ptr @.cjstring.backing)
  call void @CJ_MCC_PackageInitComplete(ptr %1)
  br label %cache.done

cache.check.ready:                                ; preds = %entry
  %2 = icmp eq i32 %cache.begin, 1
  br i1 %2, label %cache.done, label %cache.abort

cache.done:                                       ; preds = %cache.check.ready, %normalDest
  ret void

cache.unwind:                                     ; preds = %cache.execute
  %landingpad = landingpad token
          cleanup
  call void @CJ_MCC_PackageInitFail(ptr %1, i32 1)
  resume token %landingpad

cache.abort:                                      ; preds = %cache.check.ready
  call void @CJ_MCC_PackageInitAbort(ptr @_CGP7defaultiiHv, ptr @default.cjstring.materialize.0, i32 0, i32 %cache.begin)
  unreachable
}

; Function Attrs: minsize noinline optsize
define void @_CGP7defaultilHv() #17 gc "cangjie" personality ptr @"__cj_personality_v0$" !dbg !146 {
bb0:
  call void @default.cjstring.materialize.0(), !dbg !147
  %0 = load i1, ptr @has_invoked_pkg_init_literal, align 8, !dbg !148
  br i1 %0, label %bb1, label %bb2, !dbg !148

bb1:                                              ; preds = %bb0
  ret void, !dbg !148

bb2:                                              ; preds = %bb0
  store i1 true, ptr @has_invoked_pkg_init_literal, align 8
  call anyregcc void @llvm.cj.set.location(), !dbg !148
  call void @_CGP7defaultflHv(), !dbg !148
  ret void, !dbg !148
}

define void @"_CN7default10Misaligned6<init>Hv"(ptr addrspace(1) noalias %this, ptr addrspace(1) %"$BP", ptr %outerTI) #20 gc "cangjie" personality ptr @"__cj_personality_v0$" !dbg !149 {
allocas:
  %this.debug = alloca ptr, align 8
  br label %bb0

bb0:                                              ; preds = %allocas
  %addrspacecast = addrspacecast ptr addrspace(1) %this to ptr, !dbg !163
  store ptr %addrspacecast, ptr %this.debug, align 8
    #dbg_declare(ptr %this.debug, !161, !DIExpression(DW_OP_deref), !164)
  %store.elem.addr = getelementptr inbounds nuw %"record.default:Misaligned", ptr addrspace(1) %this, i32 0, i32 0, !dbg !165
  store i8 0, ptr addrspace(1) %store.elem.addr, align 1, !dbg !165
  %store.elem.addr1 = getelementptr inbounds nuw %"record.default:Misaligned", ptr addrspace(1) %this, i32 0, i32 1, !dbg !166
  store i64 0, ptr addrspace(1) %store.elem.addr1, align 1, !dbg !166
  br label %bb1, !dbg !163

bb1:                                              ; preds = %bb0
  ret void, !dbg !167
}

define void @"_CN7default3Duo6<init>Hv"(ptr addrspace(1) noalias %this, ptr addrspace(1) %"$BP", ptr %outerTI) #20 gc "cangjie" personality ptr @"__cj_personality_v0$" !dbg !168 {
allocas:
  %this.debug = alloca ptr, align 8
  br label %bb0

bb0:                                              ; preds = %allocas
  %addrspacecast = addrspacecast ptr addrspace(1) %this to ptr, !dbg !179
  store ptr %addrspacecast, ptr %this.debug, align 8
    #dbg_declare(ptr %this.debug, !177, !DIExpression(DW_OP_deref), !180)
  %store.elem.addr = getelementptr inbounds nuw %"record.default:Duo", ptr addrspace(1) %this, i32 0, i32 0, !dbg !181
  store i64 1, ptr addrspace(1) %store.elem.addr, align 1, !dbg !181
  %store.elem.addr1 = getelementptr inbounds nuw %"record.default:Duo", ptr addrspace(1) %this, i32 0, i32 1, !dbg !182
  store i64 2, ptr addrspace(1) %store.elem.addr1, align 1, !dbg !182
  br label %bb1, !dbg !179

bb1:                                              ; preds = %bb0
  ret void, !dbg !183
}

define nonnull align 8 dereferenceable(24) ptr addrspace(1) @"_CN7default4Node6<init>HlNNat6OptionICNY_Y0_EE"(ptr addrspace(1) noalias nonnull align 8 dereferenceable(24) %this, i64 noundef %v, ptr addrspace(1) %next, ptr %outerTI) #21 gc "cangjie" personality ptr @"__cj_personality_v0$" !dbg !184 {
allocas:
  %this.debug = alloca ptr addrspace(1), align 8
  store ptr addrspace(1) null, ptr %this.debug, align 8
  %v.debug = alloca i64, align 8
  %next.debug = alloca ptr addrspace(1), align 8
  store ptr addrspace(1) null, ptr %next.debug, align 8
  %alloca = alloca ptr addrspace(1), align 8
  store ptr addrspace(1) null, ptr %alloca, align 8
  br label %bb0

bb0:                                              ; preds = %allocas
  store ptr addrspace(1) %this, ptr %this.debug, align 8
    #dbg_declare(ptr %this.debug, !1061, !DIExpression(DW_OP_deref), !1066)
  store i64 %v, ptr %v.debug, align 8
    #dbg_declare(ptr %v.debug, !1063, !DIExpression(), !1067)
  store ptr addrspace(1) %next, ptr %next.debug, align 8
    #dbg_declare(ptr %next.debug, !1064, !DIExpression(), !1068)
  store ptr addrspace(1) null, ptr %alloca, align 8, !dbg !1069
  %0 = load ptr addrspace(1), ptr %this.debug, align 8, !dbg !1069
  store ptr addrspace(1) %0, ptr %alloca, align 8
  br label %bb1, !dbg !1069

bb1:                                              ; preds = %bb0
  %1 = load ptr addrspace(1), ptr %alloca, align 8, !dbg !1069
  call anyregcc void @llvm.cj.set.location(), !dbg !1070
  %call = call ptr addrspace(1) @"_CNat6Object6<init>Hv"(ptr addrspace(1) %1, ptr @"std.core:Object.ti"), !dbg !1070
  store ptr addrspace(1) %call, ptr %alloca, align 8
  %2 = load ptr addrspace(1), ptr %alloca, align 8, !dbg !1069
  %3 = load i64, ptr %v.debug, align 8, !dbg !1071
  %obj.payload = getelementptr ptr, ptr addrspace(1) %2, i32 1, !dbg !1071
  %store.elem.addr = getelementptr inbounds nuw %"ObjLayout.default:Node", ptr addrspace(1) %obj.payload, i32 0, i32 0, !dbg !1071
  store i64 %3, ptr addrspace(1) %store.elem.addr, align 1, !dbg !1071
  %4 = load ptr addrspace(1), ptr %alloca, align 8, !dbg !1069
  %5 = load ptr addrspace(1), ptr %next.debug, align 8, !dbg !1072
  %obj.payload1 = getelementptr ptr, ptr addrspace(1) %4, i32 1, !dbg !1072
  %store.elem.addr2 = getelementptr inbounds nuw %"ObjLayout.default:Node", ptr addrspace(1) %obj.payload1, i32 0, i32 1, !dbg !1072
  call void (ptr addrspace(1), ptr addrspace(1), ptr addrspace(1), ...) @llvm.cj.gcwrite.ref(ptr addrspace(1) %5, ptr addrspace(1) %4, ptr addrspace(1) %store.elem.addr2, i32 1), !dbg !1072
  %6 = load ptr addrspace(1), ptr %alloca, align 8, !dbg !1073
  ret ptr addrspace(1) %6, !dbg !1073
}

declare align 8 ptr addrspace(1) @"_CNat6Object6<init>Hv"(ptr addrspace(1) nonnull align 8 dereferenceable(8), ptr) #21 gc "cangjie"

; Function Attrs: nounwind willreturn memory(argmem: readwrite)
declare void @llvm.cj.gcwrite.ref(ptr addrspace(1), ptr addrspace(1) captures(none), ptr addrspace(1) captures(none), ...) #22

define noundef i64 @_CN7default4deepHl(i64 noundef %n) #21 gc "cangjie" personality ptr @"__cj_personality_v0$" !dbg !1074 {
allocas:
  %n.debug = alloca i64, align 8
  %alloca = alloca i64, align 8
  br label %bb0

bb0:                                              ; preds = %allocas
  store i64 %n, ptr %n.debug, align 8
    #dbg_declare(ptr %n.debug, !1078, !DIExpression(), !1079)
  br label %bb1, !dbg !1080

bb1:                                              ; preds = %bb0
  %0 = load i64, ptr %n.debug, align 8, !dbg !1081
  %LE = icmp sle i64 %0, 0, !dbg !1081
  br i1 %LE, label %bb3, label %bb2, !dbg !1082

bb3:                                              ; preds = %bb1
  store i64 0, ptr %alloca, align 8, !dbg !1083
  %1 = load i64, ptr %alloca, align 8, !dbg !1083
  ret i64 %1, !dbg !1083

bb2:                                              ; preds = %bb1
  %2 = load i64, ptr %n.debug, align 8, !dbg !1084
  %sub.overflow = call { i64, i1 } @llvm.ssub.with.overflow.i64(i64 %2, i64 1), !dbg !1084
  %3 = extractvalue { i64, i1 } %sub.overflow, 1, !dbg !1084
  %4 = call i1 @llvm.expect.i1(i1 %3, i1 false), !dbg !1084
  br i1 %4, label %overflow, label %normal, !dbg !1084, !prof !1085

normal:                                           ; preds = %bb2
  %5 = extractvalue { i64, i1 } %sub.overflow, 0, !dbg !1084
  call anyregcc void @llvm.cj.set.location(), !dbg !1086
  %call = call i64 @_CN7default4deepHl(i64 %5), !dbg !1086
  %add.overflow = call { i64, i1 } @llvm.sadd.with.overflow.i64(i64 1, i64 %call), !dbg !1087
  %6 = extractvalue { i64, i1 } %add.overflow, 1, !dbg !1087
  %7 = call i1 @llvm.expect.i1(i1 %6, i1 false), !dbg !1087
  br i1 %7, label %overflow2, label %normal1, !dbg !1087, !prof !1085

normal1:                                          ; preds = %normal
  %8 = extractvalue { i64, i1 } %add.overflow, 0, !dbg !1087
  store i64 %8, ptr %alloca, align 8, !dbg !1088
  %9 = load i64, ptr %alloca, align 8, !dbg !1088
  ret i64 %9, !dbg !1088

overflow2:                                        ; preds = %normal
  call void @"rt$CreateOverflowException_msg.cold.$const_cjstring.ciQh56PO1Hn"(), !dbg !1087
  unreachable, !dbg !1087

overflow:                                         ; preds = %bb2
  call void @"rt$CreateOverflowException_msg.cold.$const_cjstring.7wrqXNUnPzv"(), !dbg !1084
  unreachable, !dbg !1084
}

; Function Attrs: nocallback nocreateundeforpoison nofree nosync nounwind speculatable willreturn memory(none)
declare { i64, i1 } @llvm.ssub.with.overflow.i64(i64, i64) #23

; Function Attrs: nocallback nofree nosync nounwind willreturn memory(none)
declare i1 @llvm.expect.i1(i1, i1) #24

; Function Attrs: cold minsize noinline noreturn optsize
define internal void @"rt$CreateOverflowException_msg.cold.$const_cjstring.7wrqXNUnPzv"() #25 gc "cangjie" personality ptr @"__cj_personality_v0$" {
allocas:
  %string.literal = alloca %"record.std.core:String", align 8
  call void @llvm.cj.memset.p0(ptr align 8 %string.literal, i8 0, i64 16, i1 false)
  store %"record.std.core:String" zeroinitializer, ptr %string.literal, align 8
  br label %entry

entry:                                            ; preds = %allocas
  %0 = call ptr addrspace(1) @llvm.cj.gcread.static.ref(ptr @.cjstring.backing)
  %1 = getelementptr inbounds nuw %"record.std.core:String", ptr %string.literal, i32 0, i32 0
  store ptr addrspace(1) %0, ptr %1, align 8
  %2 = load i32, ptr getelementptr inbounds nuw (%"record.std.core:String", ptr @"$const_cjstring.7wrqXNUnPzv", i32 0, i32 1), align 1
  %3 = getelementptr inbounds nuw %"record.std.core:String", ptr %string.literal, i32 0, i32 1
  store i32 %2, ptr %3, align 8
  %4 = getelementptr inbounds nuw %"record.std.core:String", ptr %string.literal, i32 0, i32 2
  store i32 3, ptr %4, align 4
  %exception = call ptr addrspace(1) @"rt$CreateOverflowException_msg"(ptr %string.literal)
  call void @llvm.cj.throw.exception(ptr addrspace(1) %exception) #48
  unreachable
}

; Function Attrs: nounwind willreturn memory(argmem: read)
declare ptr addrspace(1) @llvm.cj.gcread.static.ref(ptr captures(none)) #26

; Function Attrs: noinline
declare !cj.param.layouts !1089 align 8 ptr addrspace(1) @"rt$CreateOverflowException_msg"(ptr readonly captures(none)) #27 gc "cangjie"

declare void @llvm.cj.throw.exception(ptr addrspace(1))

; Function Attrs: nounwind willreturn memory(argmem: write)
declare void @llvm.cj.memset.p0(ptr writeonly captures(none), i8, i64, i1) #28

; Function Attrs: nocallback nocreateundeforpoison nofree nosync nounwind speculatable willreturn memory(none)
declare { i64, i1 } @llvm.sadd.with.overflow.i64(i64, i64) #23

; Function Attrs: cold minsize noinline noreturn optsize
define internal void @"rt$CreateOverflowException_msg.cold.$const_cjstring.ciQh56PO1Hn"() #25 gc "cangjie" personality ptr @"__cj_personality_v0$" {
allocas:
  %string.literal = alloca %"record.std.core:String", align 8
  call void @llvm.cj.memset.p0(ptr align 8 %string.literal, i8 0, i64 16, i1 false)
  store %"record.std.core:String" zeroinitializer, ptr %string.literal, align 8
  br label %entry

entry:                                            ; preds = %allocas
  %0 = call ptr addrspace(1) @llvm.cj.gcread.static.ref(ptr @.cjstring.backing)
  %1 = getelementptr inbounds nuw %"record.std.core:String", ptr %string.literal, i32 0, i32 0
  store ptr addrspace(1) %0, ptr %1, align 8
  %2 = load i32, ptr getelementptr inbounds nuw (%"record.std.core:String", ptr @"$const_cjstring.ciQh56PO1Hn", i32 0, i32 1), align 1
  %3 = getelementptr inbounds nuw %"record.std.core:String", ptr %string.literal, i32 0, i32 1
  store i32 %2, ptr %3, align 8
  %4 = getelementptr inbounds nuw %"record.std.core:String", ptr %string.literal, i32 0, i32 2
  store i32 3, ptr %4, align 4
  %exception = call ptr addrspace(1) @"rt$CreateOverflowException_msg"(ptr %string.literal)
  call void @llvm.cj.throw.exception(ptr addrspace(1) %exception) #48
  unreachable
}

define void @"_CN7default5Mixed6<init>Hv"(ptr addrspace(1) noalias %this, ptr addrspace(1) %"$BP", ptr %outerTI) #20 gc "cangjie" personality ptr @"__cj_personality_v0$" !dbg !1090 {
allocas:
  %this.debug = alloca ptr, align 8
  br label %bb0

bb0:                                              ; preds = %allocas
  %addrspacecast = addrspacecast ptr addrspace(1) %this to ptr, !dbg !1102
  store ptr %addrspacecast, ptr %this.debug, align 8
    #dbg_declare(ptr %this.debug, !1100, !DIExpression(DW_OP_deref), !1103)
  %store.elem.addr = getelementptr inbounds nuw %"record.default:Mixed", ptr addrspace(1) %this, i32 0, i32 0, !dbg !1104
  store double 1.000000e+00, ptr addrspace(1) %store.elem.addr, align 1, !dbg !1104
  %store.elem.addr1 = getelementptr inbounds nuw %"record.default:Mixed", ptr addrspace(1) %this, i32 0, i32 1, !dbg !1105
  store i32 2, ptr addrspace(1) %store.elem.addr1, align 1, !dbg !1105
  br label %bb1, !dbg !1102

bb1:                                              ; preds = %bb0
  ret void, !dbg !1106
}

define nonnull align 8 dereferenceable(64) ptr addrspace(1) @"_CN7default5MyErr6<init>HRNat6StringE"(ptr addrspace(1) noalias nonnull align 8 dereferenceable(64) %this, ptr noalias readonly captures(none) %m, ptr %outerTI) #21 gc "cangjie" personality ptr @"__cj_personality_v0$" !dbg !1107 !cj.param.layouts !1170 {
allocas:
  %this.debug = alloca ptr addrspace(1), align 8
  store ptr addrspace(1) null, ptr %this.debug, align 8
  %m.debug = alloca ptr, align 8
  %alloca = alloca ptr addrspace(1), align 8
  store ptr addrspace(1) null, ptr %alloca, align 8
  br label %bb0

bb0:                                              ; preds = %allocas
  store ptr addrspace(1) %this, ptr %this.debug, align 8
    #dbg_declare(ptr %this.debug, !1166, !DIExpression(DW_OP_deref), !1171)
  store ptr %m, ptr %m.debug, align 8
    #dbg_declare(ptr %m.debug, !1168, !DIExpression(DW_OP_deref), !1172)
  store ptr addrspace(1) null, ptr %alloca, align 8, !dbg !1173
  %0 = load ptr addrspace(1), ptr %this.debug, align 8, !dbg !1173
  store ptr addrspace(1) %0, ptr %alloca, align 8
  br label %bb1, !dbg !1173

bb1:                                              ; preds = %bb0
  %1 = load ptr addrspace(1), ptr %alloca, align 8, !dbg !1173
  call anyregcc void @llvm.cj.set.location(), !dbg !1174
  %call = call ptr addrspace(1) @"_CNat9Exception6<init>HRNat6StringE"(ptr addrspace(1) %1, ptr %m, ptr @"std.core:Exception.ti"), !dbg !1174
  store ptr addrspace(1) %call, ptr %alloca, align 8
  %2 = load ptr addrspace(1), ptr %alloca, align 8, !dbg !1175
  ret ptr addrspace(1) %2, !dbg !1175
}

declare !cj.param.layouts !1170 nonnull align 8 dereferenceable(64) ptr addrspace(1) @"_CNat9Exception6<init>HRNat6StringE"(ptr addrspace(1) nonnull align 8 dereferenceable(64), ptr readonly captures(none), ptr) #21 gc "cangjie"

define void @"_CN7default5Small6<init>Hv"(ptr addrspace(1) noalias %this, ptr addrspace(1) %"$BP", ptr %outerTI) #20 gc "cangjie" personality ptr @"__cj_personality_v0$" !dbg !1176 {
allocas:
  %this.debug = alloca ptr, align 8
  br label %bb0

bb0:                                              ; preds = %allocas
  %addrspacecast = addrspacecast ptr addrspace(1) %this to ptr, !dbg !1186
  store ptr %addrspacecast, ptr %this.debug, align 8
    #dbg_declare(ptr %this.debug, !1184, !DIExpression(DW_OP_deref), !1187)
  %store.elem.addr = getelementptr inbounds nuw %"record.default:Small", ptr addrspace(1) %this, i32 0, i32 0, !dbg !1188
  store i8 0, ptr addrspace(1) %store.elem.addr, align 1, !dbg !1188
  %store.elem.addr1 = getelementptr inbounds nuw %"record.default:Small", ptr addrspace(1) %this, i32 0, i32 1, !dbg !1189
  store i8 0, ptr addrspace(1) %store.elem.addr1, align 1, !dbg !1189
  %store.elem.addr2 = getelementptr inbounds nuw %"record.default:Small", ptr addrspace(1) %this, i32 0, i32 2, !dbg !1190
  store i8 0, ptr addrspace(1) %store.elem.addr2, align 1, !dbg !1190
  br label %bb1, !dbg !1186

bb1:                                              ; preds = %bb0
  ret void, !dbg !1191
}

; Function Attrs: noinline
define noundef i64 @"_CN7default6<main>Hv"() #29 gc "cangjie" personality ptr @"__cj_personality_v0$" !dbg !1192 {
allocas:
  %alloca = alloca i64, align 8
  %call.sret = alloca %Unit.Type, align 8
  %head = alloca ptr addrspace(1), align 8
  store ptr addrspace(1) null, ptr %head, align 8
  %sum = alloca i64, align 8
  %alloca10 = alloca i64, align 8
  %alloca11 = alloca i64, align 8
  %alloca12 = alloca i64, align 8
  %alloca13 = alloca i1, align 1
  %alloca14 = alloca i64, align 8
  %i = alloca i64, align 8
  %arr = alloca %"record.std.core:Array<T>", align 8
  call void @llvm.cj.memset.p0(ptr align 8 %arr, i8 0, i64 24, i1 false)
  store %"record.std.core:Array<T>" zeroinitializer, ptr %arr, align 8
  call void @llvm.memset.p0.i64(ptr align 8 %arr, i8 0, i64 24, i1 false)
  %alloca17 = alloca %"record.std.core:Array<T>", align 8
  call void @llvm.cj.memset.p0(ptr align 8 %alloca17, i8 0, i64 24, i1 false)
  store %"record.std.core:Array<T>" zeroinitializer, ptr %alloca17, align 8
  call void @llvm.memset.p0.i64(ptr align 8 %alloca17, i8 0, i64 24, i1 false)
  %0 = alloca %"record.std.core:Array<T>", align 8
  call void @llvm.cj.memset.p0(ptr align 8 %0, i8 0, i64 24, i1 false)
  store %"record.std.core:Array<T>" zeroinitializer, ptr %0, align 8
  %1 = alloca %"record.std.core:Array<T>", align 8
  call void @llvm.cj.memset.p0(ptr align 8 %1, i8 0, i64 24, i1 false)
  store %"record.std.core:Array<T>" zeroinitializer, ptr %1, align 8
  %call.sret42 = alloca ptr addrspace(1), align 8
  store ptr addrspace(1) null, ptr %call.sret42, align 8
  %caught = alloca i64, align 8
  %a = alloca i32, align 4
  %d = alloca i64, align 8
  %alloca57 = alloca ptr addrspace(1), align 8
  store ptr addrspace(1) null, ptr %alloca57, align 8
  %string.literal = alloca %"record.std.core:String", align 8
  call void @llvm.cj.memset.p0(ptr align 8 %string.literal, i8 0, i64 16, i1 false)
  store %"record.std.core:String" zeroinitializer, ptr %string.literal, align 8
  %call.sret60 = alloca %Unit.Type, align 8
  %call.sret61 = alloca %Unit.Type, align 8
  %string.literal62 = alloca %"record.std.core:String", align 8
  call void @llvm.cj.memset.p0(ptr align 8 %string.literal62, i8 0, i64 16, i1 false)
  store %"record.std.core:String" zeroinitializer, ptr %string.literal62, align 8
  %call.sret63 = alloca %Unit.Type, align 8
  %call.sret64 = alloca %Unit.Type, align 8
  %string.literal65 = alloca %"record.std.core:String", align 8
  call void @llvm.cj.memset.p0(ptr align 8 %string.literal65, i8 0, i64 16, i1 false)
  store %"record.std.core:String" zeroinitializer, ptr %string.literal65, align 8
  %call.sret66 = alloca %Unit.Type, align 8
  %call.sret67 = alloca %Unit.Type, align 8
  %string.literal68 = alloca %"record.std.core:String", align 8
  call void @llvm.cj.memset.p0(ptr align 8 %string.literal68, i8 0, i64 16, i1 false)
  store %"record.std.core:String" zeroinitializer, ptr %string.literal68, align 8
  %call.sret69 = alloca %Unit.Type, align 8
  %call.sret70 = alloca %Unit.Type, align 8
  %call.sret71 = alloca %"record.std.core:String", align 8
  call void @llvm.cj.memset.p0(ptr align 8 %call.sret71, i8 0, i64 16, i1 false)
  store %"record.std.core:String" zeroinitializer, ptr %call.sret71, align 8
  call void @llvm.memset.p0.i64(ptr align 8 %call.sret71, i8 0, i64 16, i1 false)
  %call.sret72 = alloca %Unit.Type, align 8
  br label %bb0

bb0:                                              ; preds = %allocas
  br label %bb1, !dbg !1220

bb1:                                              ; preds = %bb0
  call anyregcc void @llvm.cj.set.location(), !dbg !1221
  call void @_CN7default8exerciseHv(ptr noalias writable sret(%Unit.Type) %call.sret), !dbg !1221
  store ptr addrspace(1) null, ptr %head, align 8, !dbg !1222
    #dbg_declare(ptr %head, !1196, !DIExpression(), !1222)
  store ptr addrspace(1) null, ptr %head, align 8, !dbg !1222
    #dbg_declare(ptr %sum, !1197, !DIExpression(), !1223)
  store i64 0, ptr %sum, align 8, !dbg !1223
  store i64 0, ptr %alloca10, align 8
  store i64 0, ptr %alloca11, align 8, !dbg !1224
  store i64 1000, ptr %alloca12, align 8, !dbg !1225
  br label %bb2, !dbg !1220

bb2:                                              ; preds = %bb1
  store i1 true, ptr %alloca13, align 1
  store i64 0, ptr %alloca14, align 8
  br label %bb5, !dbg !1220

bb5:                                              ; preds = %normal46, %bb2
  br label %bb10, !dbg !1220

bb10:                                             ; preds = %bb5
  %2 = load i64, ptr %alloca11, align 8, !dbg !1225
  %LT = icmp slt i64 %2, 1000, !dbg !1226
  store i1 %LT, ptr %alloca13, align 1
  br label %bb, !dbg !1220

bb:                                               ; preds = %bb10
  %3 = load i1, ptr %alloca13, align 1, !dbg !1220
  br i1 %3, label %bb3, label %bb7, !dbg !1220

bb3:                                              ; preds = %bb
    #dbg_declare(ptr %i, !1198, !DIExpression(), !1224)
  %4 = load i64, ptr %alloca11, align 8, !dbg !1224
  store i64 %4, ptr %i, align 8, !dbg !1224
  br label %bb6, !dbg !1220

bb6:                                              ; preds = %bb3
  %5 = load i64, ptr %i, align 8, !dbg !1227
  %6 = load ptr addrspace(1), ptr %head, align 8, !dbg !1228, !untrusted_ref !6
  %class.alloc = call noalias ptr addrspace(1) @llvm.cj.malloc.object(ptr @"default:Node.ti", i32 16), !dbg !1229, !TrustedSize !6
  call anyregcc void @llvm.cj.set.location(), !dbg !1229
  %call = call ptr addrspace(1) @"_CN7default4Node6<init>HlNNat6OptionICNY_Y0_EE"(ptr addrspace(1) %class.alloc, i64 %5, ptr addrspace(1) %6, ptr @"default:Node.ti"), !dbg !1229
  store ptr addrspace(1) %call, ptr %head, align 8, !dbg !1230
  store %"record.std.core:Array<T>" zeroinitializer, ptr %arr, align 8, !dbg !1231
    #dbg_declare(ptr %arr, !1199, !DIExpression(), !1231)
  %7 = load i64, ptr %i, align 8, !dbg !1232
  store %"record.std.core:Array<T>" zeroinitializer, ptr %alloca17, align 8, !dbg !1233
  %call.arg.cast = addrspacecast ptr %alloca17 to ptr addrspace(1), !dbg !1233
  %sret.generic = call ptr addrspace(1) @llvm.cj.alloca.generic(ptr @Int64.ti, i32 8), !dbg !1233
  %obj.payload = getelementptr ptr, ptr addrspace(1) %sret.generic, i32 1, !dbg !1233
  store i64 %7, ptr addrspace(1) %obj.payload, align 1, !dbg !1233
  call anyregcc void @llvm.cj.set.location(), !dbg !1233
  call void @"_CNat5ArrayIG_E6<init>HlG_"(ptr addrspace(1) %call.arg.cast, ptr addrspace(1) null, i64 16, ptr addrspace(1) %sret.generic, ptr @"std.core:Array<Int64>.ti"), !dbg !1233
  %typed.copy.src.field = getelementptr inbounds nuw %"record.std.core:Array<T>", ptr %alloca17, i32 0, i32 0, !dbg !1233
  %typed.copy.dst.field = getelementptr inbounds nuw %"record.std.core:Array<T>", ptr %0, i32 0, i32 0, !dbg !1233
  %typed.copy.leaf = load ptr addrspace(1), ptr %typed.copy.src.field, align 8, !dbg !1233
  store ptr addrspace(1) %typed.copy.leaf, ptr %typed.copy.dst.field, align 8, !dbg !1233
  %typed.copy.src.field18 = getelementptr inbounds nuw %"record.std.core:Array<T>", ptr %alloca17, i32 0, i32 1, !dbg !1233
  %typed.copy.dst.field19 = getelementptr inbounds nuw %"record.std.core:Array<T>", ptr %0, i32 0, i32 1, !dbg !1233
  %typed.copy.leaf20 = load i64, ptr %typed.copy.src.field18, align 8, !dbg !1233
  store i64 %typed.copy.leaf20, ptr %typed.copy.dst.field19, align 8, !dbg !1233
  %typed.copy.src.field21 = getelementptr inbounds nuw %"record.std.core:Array<T>", ptr %alloca17, i32 0, i32 2, !dbg !1233
  %typed.copy.dst.field22 = getelementptr inbounds nuw %"record.std.core:Array<T>", ptr %0, i32 0, i32 2, !dbg !1233
  %typed.copy.leaf23 = load i64, ptr %typed.copy.src.field21, align 8, !dbg !1233
  store i64 %typed.copy.leaf23, ptr %typed.copy.dst.field22, align 8, !dbg !1233
  %typed.copy.src.field24 = getelementptr inbounds nuw %"record.std.core:Array<T>", ptr %0, i32 0, i32 0, !dbg !1231
  %typed.copy.dst.field25 = getelementptr inbounds nuw %"record.std.core:Array<T>", ptr %arr, i32 0, i32 0, !dbg !1231
  %typed.copy.leaf26 = load ptr addrspace(1), ptr %typed.copy.src.field24, align 8, !dbg !1231
  store ptr addrspace(1) %typed.copy.leaf26, ptr %typed.copy.dst.field25, align 8, !dbg !1231
  %typed.copy.src.field27 = getelementptr inbounds nuw %"record.std.core:Array<T>", ptr %0, i32 0, i32 1, !dbg !1231
  %typed.copy.dst.field28 = getelementptr inbounds nuw %"record.std.core:Array<T>", ptr %arr, i32 0, i32 1, !dbg !1231
  %typed.copy.leaf29 = load i64, ptr %typed.copy.src.field27, align 8, !dbg !1231
  store i64 %typed.copy.leaf29, ptr %typed.copy.dst.field28, align 8, !dbg !1231
  %typed.copy.src.field30 = getelementptr inbounds nuw %"record.std.core:Array<T>", ptr %0, i32 0, i32 2, !dbg !1231
  %typed.copy.dst.field31 = getelementptr inbounds nuw %"record.std.core:Array<T>", ptr %arr, i32 0, i32 2, !dbg !1231
  %typed.copy.leaf32 = load i64, ptr %typed.copy.src.field30, align 8, !dbg !1231
  store i64 %typed.copy.leaf32, ptr %typed.copy.dst.field31, align 8, !dbg !1231
  %8 = load i64, ptr %sum, align 8, !dbg !1220
  %typed.copy.src.field33 = getelementptr inbounds nuw %"record.std.core:Array<T>", ptr %arr, i32 0, i32 0, !dbg !1234
  %typed.copy.dst.field34 = getelementptr inbounds nuw %"record.std.core:Array<T>", ptr %1, i32 0, i32 0, !dbg !1234
  %typed.copy.leaf35 = load ptr addrspace(1), ptr %typed.copy.src.field33, align 8, !dbg !1234
  store ptr addrspace(1) %typed.copy.leaf35, ptr %typed.copy.dst.field34, align 8, !dbg !1234
  %typed.copy.src.field36 = getelementptr inbounds nuw %"record.std.core:Array<T>", ptr %arr, i32 0, i32 1, !dbg !1234
  %typed.copy.dst.field37 = getelementptr inbounds nuw %"record.std.core:Array<T>", ptr %1, i32 0, i32 1, !dbg !1234
  %typed.copy.leaf38 = load i64, ptr %typed.copy.src.field36, align 8, !dbg !1234
  store i64 %typed.copy.leaf38, ptr %typed.copy.dst.field37, align 8, !dbg !1234
  %typed.copy.src.field39 = getelementptr inbounds nuw %"record.std.core:Array<T>", ptr %arr, i32 0, i32 2, !dbg !1234
  %typed.copy.dst.field40 = getelementptr inbounds nuw %"record.std.core:Array<T>", ptr %1, i32 0, i32 2, !dbg !1234
  %typed.copy.leaf41 = load i64, ptr %typed.copy.src.field39, align 8, !dbg !1234
  store i64 %typed.copy.leaf41, ptr %typed.copy.dst.field40, align 8, !dbg !1234
  store ptr addrspace(1) null, ptr %call.sret42, align 8, !dbg !1234
  %sret.generic43 = call ptr addrspace(1) @llvm.cj.alloca.generic(ptr @Int64.ti, i32 8), !dbg !1234
  store ptr addrspace(1) %sret.generic43, ptr %call.sret42, align 8, !dbg !1234
  call anyregcc void @llvm.cj.set.location(), !dbg !1234
  call void @_CNat5ArrayIG_EixHl(ptr noalias writable sret(ptr addrspace(1)) %call.sret42, ptr %1, i64 3, ptr @"std.core:Array<Int64>.ti"), !dbg !1234
  %sret.load = load ptr addrspace(1), ptr %call.sret42, align 8, !dbg !1234
  %obj.payload44 = getelementptr ptr, ptr addrspace(1) %sret.load, i32 1, !dbg !1234
  %9 = load i64, ptr addrspace(1) %obj.payload44, align 1, !dbg !1234
  %add.overflow = call { i64, i1 } @llvm.sadd.with.overflow.i64(i64 %8, i64 %9), !dbg !1235
  %10 = extractvalue { i64, i1 } %add.overflow, 1, !dbg !1235
  %11 = call i1 @llvm.expect.i1(i1 %10, i1 false), !dbg !1235
  br i1 %11, label %overflow, label %normal, !dbg !1235, !prof !1085

normal:                                           ; preds = %bb6
  %12 = extractvalue { i64, i1 } %add.overflow, 0, !dbg !1235
  store i64 %12, ptr %sum, align 8
  br label %bb4, !dbg !1220

overflow:                                         ; preds = %bb6
  call void @"rt$CreateOverflowException_msg.cold.$const_cjstring.ciQh56PO1Hn"(), !dbg !1235
  unreachable, !dbg !1235

bb4:                                              ; preds = %normal
  br label %bb8, !dbg !1220

bb8:                                              ; preds = %bb4
  %13 = load i64, ptr %alloca11, align 8, !dbg !1220
  %add.overflow45 = call { i64, i1 } @llvm.sadd.with.overflow.i64(i64 %13, i64 1), !dbg !1226
  %14 = extractvalue { i64, i1 } %add.overflow45, 1, !dbg !1226
  %15 = call i1 @llvm.expect.i1(i1 %14, i1 false), !dbg !1226
  br i1 %15, label %overflow47, label %normal46, !dbg !1226, !prof !1085

normal46:                                         ; preds = %bb8
  %16 = extractvalue { i64, i1 } %add.overflow45, 0, !dbg !1226
  store i64 %16, ptr %alloca11, align 8
  br label %bb5, !dbg !1220

overflow47:                                       ; preds = %bb8
  call void @"rt$CreateOverflowException_msg.cold.$const_cjstring.ciQh56PO1Hn"(), !dbg !1226
  unreachable, !dbg !1226

bb7:                                              ; preds = %bb
  br label %bb11, !dbg !1220

bb11:                                             ; preds = %bb7
  br label %bb13, !dbg !1220

bb13:                                             ; preds = %bb11
    #dbg_declare(ptr %caught, !1216, !DIExpression(), !1236)
  store i64 0, ptr %caught, align 8, !dbg !1236
  br label %bb16, !dbg !1237

bb16:                                             ; preds = %bb13
  %17 = load i64, ptr %sum, align 8, !dbg !1239
  call anyregcc void @llvm.cj.set.location(), !dbg !1240
  %call49 = invoke i64 @_CN7default7throwerHl(i64 5)
          to label %normalDest unwind label %bb15, !dbg !1240

normalDest:                                       ; preds = %bb16
  br label %bb17, !dbg !1240

bb17:                                             ; preds = %normalDest
  %add.overflow50 = call { i64, i1 } @llvm.sadd.with.overflow.i64(i64 %17, i64 %call49), !dbg !1241
  %18 = extractvalue { i64, i1 } %add.overflow50, 1, !dbg !1241
  %19 = call i1 @llvm.expect.i1(i1 %18, i1 false), !dbg !1241
  br i1 %19, label %overflow52, label %normal51, !dbg !1241, !prof !1085

normal51:                                         ; preds = %bb17
  %20 = extractvalue { i64, i1 } %add.overflow50, 0, !dbg !1241
  br label %bb18, !dbg !1241

overflow52:                                       ; preds = %bb17
  invoke void @"rt$CreateOverflowException_msg.cold.$const_cjstring.ciQh56PO1Hn"()
          to label %normalDest53 unwind label %bb15, !dbg !1241

normalDest53:                                     ; preds = %overflow52
  unreachable, !dbg !1241

bb18:                                             ; preds = %normal51
  store i64 %20, ptr %sum, align 8
  br label %bb14, !dbg !1237

bb14:                                             ; preds = %bb21, %bb18
    #dbg_declare(ptr %a, !1217, !DIExpression(), !1242)
  br label %bb22, !dbg !1220

bb22:                                             ; preds = %bb14
  %21 = call i32 @abs(i32 -7), !dbg !1243
  store i32 %21, ptr %a, align 4, !dbg !1242
    #dbg_declare(ptr %d, !1219, !DIExpression(), !1244)
  call anyregcc void @llvm.cj.set.location(), !dbg !1245
  %call56 = call i64 @_CN7default4deepHl(i64 500), !dbg !1245
  store i64 %call56, ptr %d, align 8, !dbg !1244
  br label %bb23, !dbg !1220

bb23:                                             ; preds = %bb22
  store ptr addrspace(1) null, ptr %alloca57, align 8, !dbg !1220
  %class.alloc58 = call noalias ptr addrspace(1) @llvm.cj.malloc.object(ptr @"std.core:StringBuilder.ti", i32 32), !dbg !1246
  call anyregcc void @llvm.cj.set.location(), !dbg !1246
  %call59 = call ptr addrspace(1) @"_CNat13StringBuilder6<init>Hl"(ptr addrspace(1) %class.alloc58, i64 67, ptr @"std.core:StringBuilder.ti"), !dbg !1246
  store ptr addrspace(1) %call59, ptr %alloca57, align 8
  %22 = load ptr addrspace(1), ptr %alloca57, align 8, !dbg !1247
  %23 = call ptr addrspace(1) @llvm.cj.gcread.static.ref(ptr @.cjstring.backing), !dbg !1247
  %24 = getelementptr inbounds nuw %"record.std.core:String", ptr %string.literal, i32 0, i32 0, !dbg !1247
  store ptr addrspace(1) %23, ptr %24, align 8, !dbg !1247
  %25 = load i32, ptr getelementptr inbounds nuw (%"record.std.core:String", ptr @"$const_cjstring.63Yt-G6OULI", i32 0, i32 1), align 1, !dbg !1247
  %26 = getelementptr inbounds nuw %"record.std.core:String", ptr %string.literal, i32 0, i32 1, !dbg !1247
  store i32 %25, ptr %26, align 8, !dbg !1247
  %27 = getelementptr inbounds nuw %"record.std.core:String", ptr %string.literal, i32 0, i32 2, !dbg !1247
  store i32 8, ptr %27, align 4, !dbg !1247
  call anyregcc void @llvm.cj.set.location(), !dbg !1247
  call void @_CNat13StringBuilder6appendHRNat6StringE(ptr noalias writable sret(%Unit.Type) %call.sret60, ptr addrspace(1) %22, ptr %string.literal, ptr @"std.core:StringBuilder.ti"), !dbg !1247
  %28 = load ptr addrspace(1), ptr %alloca57, align 8, !dbg !1248
  br label %bb24, !dbg !1220

bb24:                                             ; preds = %bb23
  %29 = load i64, ptr %sum, align 8, !dbg !1249
  call anyregcc void @llvm.cj.set.location(), !dbg !1248
  call void @_CNat13StringBuilder6appendHl(ptr noalias writable sret(%Unit.Type) %call.sret61, ptr addrspace(1) %28, i64 %29, ptr @"std.core:StringBuilder.ti"), !dbg !1248
  %30 = load ptr addrspace(1), ptr %alloca57, align 8, !dbg !1250
  %31 = call ptr addrspace(1) @llvm.cj.gcread.static.ref(ptr @.cjstring.backing), !dbg !1250
  %32 = getelementptr inbounds nuw %"record.std.core:String", ptr %string.literal62, i32 0, i32 0, !dbg !1250
  store ptr addrspace(1) %31, ptr %32, align 8, !dbg !1250
  %33 = load i32, ptr getelementptr inbounds nuw (%"record.std.core:String", ptr @"$const_cjstring.3AJSwyGqkgc", i32 0, i32 1), align 1, !dbg !1250
  %34 = getelementptr inbounds nuw %"record.std.core:String", ptr %string.literal62, i32 0, i32 1, !dbg !1250
  store i32 %33, ptr %34, align 8, !dbg !1250
  %35 = getelementptr inbounds nuw %"record.std.core:String", ptr %string.literal62, i32 0, i32 2, !dbg !1250
  store i32 8, ptr %35, align 4, !dbg !1250
  call anyregcc void @llvm.cj.set.location(), !dbg !1250
  call void @_CNat13StringBuilder6appendHRNat6StringE(ptr noalias writable sret(%Unit.Type) %call.sret63, ptr addrspace(1) %30, ptr %string.literal62, ptr @"std.core:StringBuilder.ti"), !dbg !1250
  %36 = load ptr addrspace(1), ptr %alloca57, align 8, !dbg !1251
  br label %bb25, !dbg !1220

bb25:                                             ; preds = %bb24
  %37 = load i64, ptr %caught, align 8, !dbg !1252
  call anyregcc void @llvm.cj.set.location(), !dbg !1251
  call void @_CNat13StringBuilder6appendHl(ptr noalias writable sret(%Unit.Type) %call.sret64, ptr addrspace(1) %36, i64 %37, ptr @"std.core:StringBuilder.ti"), !dbg !1251
  %38 = load ptr addrspace(1), ptr %alloca57, align 8, !dbg !1253
  %39 = call ptr addrspace(1) @llvm.cj.gcread.static.ref(ptr @.cjstring.backing), !dbg !1253
  %40 = getelementptr inbounds nuw %"record.std.core:String", ptr %string.literal65, i32 0, i32 0, !dbg !1253
  store ptr addrspace(1) %39, ptr %40, align 8, !dbg !1253
  %41 = load i32, ptr getelementptr inbounds nuw (%"record.std.core:String", ptr @"$const_cjstring.9tjeU0W7ECu", i32 0, i32 1), align 1, !dbg !1253
  %42 = getelementptr inbounds nuw %"record.std.core:String", ptr %string.literal65, i32 0, i32 1, !dbg !1253
  store i32 %41, ptr %42, align 8, !dbg !1253
  %43 = getelementptr inbounds nuw %"record.std.core:String", ptr %string.literal65, i32 0, i32 2, !dbg !1253
  store i32 5, ptr %43, align 4, !dbg !1253
  call anyregcc void @llvm.cj.set.location(), !dbg !1253
  call void @_CNat13StringBuilder6appendHRNat6StringE(ptr noalias writable sret(%Unit.Type) %call.sret66, ptr addrspace(1) %38, ptr %string.literal65, ptr @"std.core:StringBuilder.ti"), !dbg !1253
  %44 = load ptr addrspace(1), ptr %alloca57, align 8, !dbg !1254
  br label %bb26, !dbg !1220

bb26:                                             ; preds = %bb25
  %45 = load i32, ptr %a, align 4, !dbg !1255
  call anyregcc void @llvm.cj.set.location(), !dbg !1254
  call void @_CNat13StringBuilder6appendHi(ptr noalias writable sret(%Unit.Type) %call.sret67, ptr addrspace(1) %44, i32 %45, ptr @"std.core:StringBuilder.ti"), !dbg !1254
  %46 = load ptr addrspace(1), ptr %alloca57, align 8, !dbg !1256
  %47 = call ptr addrspace(1) @llvm.cj.gcread.static.ref(ptr @.cjstring.backing), !dbg !1256
  %48 = getelementptr inbounds nuw %"record.std.core:String", ptr %string.literal68, i32 0, i32 0, !dbg !1256
  store ptr addrspace(1) %47, ptr %48, align 8, !dbg !1256
  %49 = load i32, ptr getelementptr inbounds nuw (%"record.std.core:String", ptr @"$const_cjstring.aKfb34q1PcX", i32 0, i32 1), align 1, !dbg !1256
  %50 = getelementptr inbounds nuw %"record.std.core:String", ptr %string.literal68, i32 0, i32 1, !dbg !1256
  store i32 %49, ptr %50, align 8, !dbg !1256
  %51 = getelementptr inbounds nuw %"record.std.core:String", ptr %string.literal68, i32 0, i32 2, !dbg !1256
  store i32 6, ptr %51, align 4, !dbg !1256
  call anyregcc void @llvm.cj.set.location(), !dbg !1256
  call void @_CNat13StringBuilder6appendHRNat6StringE(ptr noalias writable sret(%Unit.Type) %call.sret69, ptr addrspace(1) %46, ptr %string.literal68, ptr @"std.core:StringBuilder.ti"), !dbg !1256
  %52 = load ptr addrspace(1), ptr %alloca57, align 8, !dbg !1257
  br label %bb27, !dbg !1220

bb27:                                             ; preds = %bb26
  %53 = load i64, ptr %d, align 8, !dbg !1258
  call anyregcc void @llvm.cj.set.location(), !dbg !1257
  call void @_CNat13StringBuilder6appendHl(ptr noalias writable sret(%Unit.Type) %call.sret70, ptr addrspace(1) %52, i64 %53, ptr @"std.core:StringBuilder.ti"), !dbg !1257
  %54 = load ptr addrspace(1), ptr %alloca57, align 8, !dbg !1246
  call anyregcc void @llvm.cj.set.location(), !dbg !1246
  call void @_CNat13StringBuilder8toStringHv(ptr noalias writable sret(%"record.std.core:String") %call.sret71, ptr addrspace(1) %54, ptr @"std.core:StringBuilder.ti"), !dbg !1246
  call anyregcc void @llvm.cj.set.location(), !dbg !1259
  call void @_CNat7printlnHRNat6StringE(ptr noalias writable sret(%Unit.Type) %call.sret72, ptr %call.sret71), !dbg !1259
  store i64 0, ptr %alloca, align 8, !dbg !1260
  %55 = load i64, ptr %alloca, align 8, !dbg !1260
  ret i64 %55, !dbg !1260

bb15:                                             ; preds = %overflow52, %bb16
  %landingpad = landingpad token
          catch ptr @"default:MyErr.ti"
  %exception.wrapper = call ptr @llvm.cj.get.exception.wrapper(), !dbg !1220
  %post.throw = call ptr addrspace(1) @llvm.cj.post.throw.exception(ptr %exception.wrapper), !dbg !1220
  %ti = load ptr, ptr addrspace(1) %post.throw, align 8, !dbg !1220, !invariant.load !6
  %56 = call i1 @llvm.cj.is.subtype(ptr %ti, ptr @"default:MyErr.ti"), !dbg !1220
  br i1 %56, label %bb19, label %bb20, !dbg !1220

bb19:                                             ; preds = %bb15
  br label %bb21, !dbg !1220

bb21:                                             ; preds = %bb19
  store i64 1, ptr %caught, align 8, !dbg !1261
  br label %bb14, !dbg !1263

bb20:                                             ; preds = %bb15
  call void @llvm.cj.throw.exception(ptr addrspace(1) %post.throw) #48, !dbg !1263
  unreachable, !dbg !1263
}

define void @_CN7default8exerciseHv(ptr noalias writable sret(%Unit.Type) %0) #21 gc "cangjie" personality ptr @"__cj_personality_v0$" !dbg !1264 {
allocas:
  %x = alloca %"record.default:BigAlign", align 16
  call void @llvm.memset.p0.i64(ptr align 16 %x, i8 0, i64 16, i1 false)
  %alloca = alloca %"record.default:BigAlign", align 16
  call void @llvm.memset.p0.i64(ptr align 16 %alloca, i8 0, i64 16, i1 false)
  %1 = alloca %"record.default:BigAlign", align 16
  %y = alloca i8, align 1
  %enum.val = alloca [13 x i8], align 1
  %enum.val4 = alloca %"enum.default:Maybe", align 8
  call void @llvm.memset.p0.i64(ptr align 8 %enum.val4, i8 0, i64 16, i1 false)
  %alloca5 = alloca %"record.default:Mixed", align 8
  call void @llvm.memset.p0.i64(ptr align 8 %alloca5, i8 0, i64 16, i1 false)
  %2 = alloca %"record.default:Mixed", align 8
  %arg.copy = alloca { double, i32 }, align 8
  %3 = alloca %"record.default:Mixed", align 8
  call void @llvm.memset.p0.i64(ptr align 8 %3, i8 0, i64 16, i1 false)
  %cffi = alloca { double, i32 }, align 8
  %alloca13 = alloca %"record.default:Triple", align 8
  call void @llvm.memset.p0.i64(ptr align 8 %alloca13, i8 0, i64 24, i1 false)
  %4 = alloca %"record.default:Triple", align 8
  %5 = alloca %"record.default:Triple", align 8
  call void @llvm.memset.p0.i64(ptr align 8 %5, i8 0, i64 24, i1 false)
  %alloca24 = alloca %"record.default:Small", align 8
  call void @llvm.memset.p0.i64(ptr align 8 %alloca24, i8 0, i64 3, i1 false)
  %6 = alloca %"record.default:Small", align 8
  %cffi.coerce = alloca i24, align 4
  %7 = alloca %"record.default:Small", align 8
  call void @llvm.memset.p0.i64(ptr align 8 %7, i8 0, i64 3, i1 false)
  %cffi35 = alloca i24, align 4
  %8 = alloca %"record.default:BigAlign", align 16
  %9 = alloca %"record.default:BigAlign", align 16
  call void @llvm.memset.p0.i64(ptr align 16 %9, i8 0, i64 16, i1 false)
  %cffi41 = alloca i8, align 1
  %alloca42 = alloca %"record.default:Misaligned", align 8
  call void @llvm.memset.p0.i64(ptr align 8 %alloca42, i8 0, i64 9, i1 false)
  %10 = alloca %"record.default:Misaligned", align 8
  %11 = alloca %"record.default:Misaligned", align 8
  call void @llvm.memset.p0.i64(ptr align 8 %11, i8 0, i64 9, i1 false)
  %alloca50 = alloca %"record.default:Duo", align 8
  call void @llvm.memset.p0.i64(ptr align 8 %alloca50, i8 0, i64 16, i1 false)
  %12 = alloca %"record.default:Duo", align 8
  %arg.copy58 = alloca { i64, i64 }, align 8
  %13 = alloca %"record.default:Duo", align 8
  call void @llvm.memset.p0.i64(ptr align 8 %13, i8 0, i64 16, i1 false)
  %cffi59 = alloca { i64, i64 }, align 8
  %alloca60 = alloca %"record.default:Duo", align 8
  call void @llvm.memset.p0.i64(ptr align 8 %alloca60, i8 0, i64 16, i1 false)
  %14 = alloca %"record.default:Duo", align 8
  br label %bb0

bb0:                                              ; preds = %allocas
  br label %bb1, !dbg !1273

bb1:                                              ; preds = %bb0
    #dbg_declare(ptr %x, !1266, !DIExpression(), !1274)
  %call.arg.cast = addrspacecast ptr %alloca to ptr addrspace(1), !dbg !1275
  call anyregcc void @llvm.cj.set.location(), !dbg !1275
  call void @"_CN7default8BigAlign6<init>Hv"(ptr addrspace(1) %call.arg.cast, ptr addrspace(1) null, ptr @"default:BigAlign.ti"), !dbg !1275
  %typed.copy.src.field = getelementptr inbounds nuw %"record.default:BigAlign", ptr %alloca, i32 0, i32 0, !dbg !1275
  %typed.copy.dst.field = getelementptr inbounds nuw %"record.default:BigAlign", ptr %1, i32 0, i32 0, !dbg !1275
  %typed.copy.leaf = load i8, ptr %typed.copy.src.field, align 16, !dbg !1275
  store i8 %typed.copy.leaf, ptr %typed.copy.dst.field, align 16, !dbg !1275
  %typed.copy.src.field1 = getelementptr inbounds nuw %"record.default:BigAlign", ptr %alloca, i32 0, i32 1, !dbg !1275
  %typed.copy.dst.field2 = getelementptr inbounds nuw %"record.default:BigAlign", ptr %1, i32 0, i32 1, !dbg !1275
  call void @llvm.cj.copy.no.ref.struct.i64(ptr %typed.copy.dst.field2, ptr %typed.copy.src.field1, i64 15), !dbg !1275, !AggType !1276
  call void @llvm.cj.copy.no.ref.struct.i64(ptr %x, ptr %1, i64 16), !dbg !1274, !AggType !63
    #dbg_declare(ptr %y, !1271, !DIExpression(), !1277)
  %15 = getelementptr inbounds i8, ptr %enum.val, i32 0, !dbg !1278
  store i32 0, ptr %15, align 1, !dbg !1278
  %16 = getelementptr inbounds i8, ptr %enum.val, i32 4, !dbg !1278
  store i8 2, ptr %16, align 1, !dbg !1278
  %17 = getelementptr inbounds i8, ptr %enum.val, i32 5, !dbg !1278
  store i64 3, ptr %17, align 1, !dbg !1278
  %18 = getelementptr inbounds nuw %"enum.default:Maybe", ptr %enum.val4, i32 0, i32 0, !dbg !1279
  store i1 false, ptr %18, align 8, !dbg !1279
  %19 = getelementptr inbounds nuw %"enum.default:Maybe", ptr %enum.val4, i32 0, i32 1, !dbg !1279
  store i64 3, ptr %19, align 8, !dbg !1279
  call anyregcc void @llvm.cj.set.location(), !dbg !1280
  %call = call i8 @_CN7default7witnessHT1_hmENNY_7PayloadENNY_5MaybeE(ptr @"$const_tuple.Q0fvMJ2Vs+", ptr %enum.val, ptr %enum.val4), !dbg !1280
  store i8 %call, ptr %y, align 1, !dbg !1277
  br label %bb2, !dbg !1273

bb2:                                              ; preds = %bb1
  %call.arg.cast6 = addrspacecast ptr %alloca5 to ptr addrspace(1), !dbg !1281
  call anyregcc void @llvm.cj.set.location(), !dbg !1281
  call void @"_CN7default5Mixed6<init>Hv"(ptr addrspace(1) %call.arg.cast6, ptr addrspace(1) null, ptr @"default:Mixed.ti"), !dbg !1281
  %typed.copy.src.field7 = getelementptr inbounds nuw %"record.default:Mixed", ptr %alloca5, i32 0, i32 0, !dbg !1281
  %typed.copy.dst.field8 = getelementptr inbounds nuw %"record.default:Mixed", ptr %2, i32 0, i32 0, !dbg !1281
  %typed.copy.leaf9 = load double, ptr %typed.copy.src.field7, align 8, !dbg !1281
  store double %typed.copy.leaf9, ptr %typed.copy.dst.field8, align 8, !dbg !1281
  %typed.copy.src.field10 = getelementptr inbounds nuw %"record.default:Mixed", ptr %alloca5, i32 0, i32 1, !dbg !1281
  %typed.copy.dst.field11 = getelementptr inbounds nuw %"record.default:Mixed", ptr %2, i32 0, i32 1, !dbg !1281
  %typed.copy.leaf12 = load i32, ptr %typed.copy.src.field10, align 8, !dbg !1281
  store i32 %typed.copy.leaf12, ptr %typed.copy.dst.field11, align 8, !dbg !1281
  call void @llvm.memcpy.p0.p0.i64(ptr align 8 %arg.copy, ptr align 8 %2, i64 16, i1 false), !dbg !1282
  %20 = getelementptr inbounds nuw { double, i32 }, ptr %arg.copy, i32 0, i32 0, !dbg !1282
  %21 = load double, ptr %20, align 8, !dbg !1282
  %22 = getelementptr inbounds nuw { double, i32 }, ptr %arg.copy, i32 0, i32 1, !dbg !1282
  %23 = load i32, ptr %22, align 8, !dbg !1282
  %24 = call { double, i32 } @probeMix(double %21, i32 %23), !dbg !1282
  store { double, i32 } %24, ptr %cffi, align 8, !dbg !1282
  call void @llvm.memcpy.p0.p0.i64(ptr align 8 %3, ptr align 8 %cffi, i64 16, i1 false), !dbg !1282
  %call.arg.cast14 = addrspacecast ptr %alloca13 to ptr addrspace(1), !dbg !1283
  call anyregcc void @llvm.cj.set.location(), !dbg !1283
  call void @"_CN7default6Triple6<init>Hv"(ptr addrspace(1) %call.arg.cast14, ptr addrspace(1) null, ptr @"default:Triple.ti"), !dbg !1283
  %typed.copy.src.field15 = getelementptr inbounds nuw %"record.default:Triple", ptr %alloca13, i32 0, i32 0, !dbg !1283
  %typed.copy.dst.field16 = getelementptr inbounds nuw %"record.default:Triple", ptr %4, i32 0, i32 0, !dbg !1283
  %typed.copy.leaf17 = load double, ptr %typed.copy.src.field15, align 8, !dbg !1283
  store double %typed.copy.leaf17, ptr %typed.copy.dst.field16, align 8, !dbg !1283
  %typed.copy.src.field18 = getelementptr inbounds nuw %"record.default:Triple", ptr %alloca13, i32 0, i32 1, !dbg !1283
  %typed.copy.dst.field19 = getelementptr inbounds nuw %"record.default:Triple", ptr %4, i32 0, i32 1, !dbg !1283
  %typed.copy.leaf20 = load double, ptr %typed.copy.src.field18, align 8, !dbg !1283
  store double %typed.copy.leaf20, ptr %typed.copy.dst.field19, align 8, !dbg !1283
  %typed.copy.src.field21 = getelementptr inbounds nuw %"record.default:Triple", ptr %alloca13, i32 0, i32 2, !dbg !1283
  %typed.copy.dst.field22 = getelementptr inbounds nuw %"record.default:Triple", ptr %4, i32 0, i32 2, !dbg !1283
  %typed.copy.leaf23 = load double, ptr %typed.copy.src.field21, align 8, !dbg !1283
  store double %typed.copy.leaf23, ptr %typed.copy.dst.field22, align 8, !dbg !1283
  call void @probeHfa(ptr noalias writable sret(%"record.default:Triple") align 8 %5, ptr byval(%"record.default:Triple") align 8 %4), !dbg !1284
  %call.arg.cast25 = addrspacecast ptr %alloca24 to ptr addrspace(1), !dbg !1285
  call anyregcc void @llvm.cj.set.location(), !dbg !1285
  call void @"_CN7default5Small6<init>Hv"(ptr addrspace(1) %call.arg.cast25, ptr addrspace(1) null, ptr @"default:Small.ti"), !dbg !1285
  %typed.copy.src.field26 = getelementptr inbounds nuw %"record.default:Small", ptr %alloca24, i32 0, i32 0, !dbg !1285
  %typed.copy.dst.field27 = getelementptr inbounds nuw %"record.default:Small", ptr %6, i32 0, i32 0, !dbg !1285
  %typed.copy.leaf28 = load i8, ptr %typed.copy.src.field26, align 8, !dbg !1285
  store i8 %typed.copy.leaf28, ptr %typed.copy.dst.field27, align 8, !dbg !1285
  %typed.copy.src.field29 = getelementptr inbounds nuw %"record.default:Small", ptr %alloca24, i32 0, i32 1, !dbg !1285
  %typed.copy.dst.field30 = getelementptr inbounds nuw %"record.default:Small", ptr %6, i32 0, i32 1, !dbg !1285
  %typed.copy.leaf31 = load i8, ptr %typed.copy.src.field29, align 1, !dbg !1285
  store i8 %typed.copy.leaf31, ptr %typed.copy.dst.field30, align 1, !dbg !1285
  %typed.copy.src.field32 = getelementptr inbounds nuw %"record.default:Small", ptr %alloca24, i32 0, i32 2, !dbg !1285
  %typed.copy.dst.field33 = getelementptr inbounds nuw %"record.default:Small", ptr %6, i32 0, i32 2, !dbg !1285
  %typed.copy.leaf34 = load i8, ptr %typed.copy.src.field32, align 2, !dbg !1285
  store i8 %typed.copy.leaf34, ptr %typed.copy.dst.field33, align 2, !dbg !1285
  store i24 0, ptr %cffi.coerce, align 4, !dbg !1286
  call void @llvm.memcpy.p0.p0.i64(ptr align 4 %cffi.coerce, ptr align 8 %6, i64 3, i1 false), !dbg !1286
  %25 = load i24, ptr %cffi.coerce, align 4, !dbg !1286
  %26 = call i24 @probeOdd(i24 %25), !dbg !1286
  store i24 %26, ptr %cffi35, align 4, !dbg !1286
  call void @llvm.memcpy.p0.p0.i64(ptr align 8 %7, ptr align 4 %cffi35, i64 3, i1 false), !dbg !1286
  %typed.copy.src.field36 = getelementptr inbounds nuw %"record.default:BigAlign", ptr %x, i32 0, i32 0, !dbg !1287
  %typed.copy.dst.field37 = getelementptr inbounds nuw %"record.default:BigAlign", ptr %8, i32 0, i32 0, !dbg !1287
  %typed.copy.leaf38 = load i8, ptr %typed.copy.src.field36, align 16, !dbg !1287
  store i8 %typed.copy.leaf38, ptr %typed.copy.dst.field37, align 16, !dbg !1287
  %typed.copy.src.field39 = getelementptr inbounds nuw %"record.default:BigAlign", ptr %x, i32 0, i32 1, !dbg !1287
  %typed.copy.dst.field40 = getelementptr inbounds nuw %"record.default:BigAlign", ptr %8, i32 0, i32 1, !dbg !1287
  call void @llvm.cj.copy.no.ref.struct.i64(ptr %typed.copy.dst.field40, ptr %typed.copy.src.field39, i64 15), !dbg !1287, !AggType !1276
  %27 = load i8, ptr %8, align 16, !dbg !1288
  %28 = call i8 @probeAlign(i8 %27), !dbg !1288
  store i8 %28, ptr %cffi41, align 1, !dbg !1288
  call void @llvm.memcpy.p0.p0.i64(ptr align 16 %9, ptr align 1 %cffi41, i64 1, i1 false), !dbg !1288
  %call.arg.cast43 = addrspacecast ptr %alloca42 to ptr addrspace(1), !dbg !1289
  call anyregcc void @llvm.cj.set.location(), !dbg !1289
  call void @"_CN7default10Misaligned6<init>Hv"(ptr addrspace(1) %call.arg.cast43, ptr addrspace(1) null, ptr @"default:Misaligned.ti"), !dbg !1289
  %typed.copy.src.field44 = getelementptr inbounds nuw %"record.default:Misaligned", ptr %alloca42, i32 0, i32 0, !dbg !1289
  %typed.copy.dst.field45 = getelementptr inbounds nuw %"record.default:Misaligned", ptr %10, i32 0, i32 0, !dbg !1289
  %typed.copy.leaf46 = load i8, ptr %typed.copy.src.field44, align 8, !dbg !1289
  store i8 %typed.copy.leaf46, ptr %typed.copy.dst.field45, align 8, !dbg !1289
  %typed.copy.src.field47 = getelementptr inbounds nuw %"record.default:Misaligned", ptr %alloca42, i32 0, i32 1, !dbg !1289
  %typed.copy.dst.field48 = getelementptr inbounds nuw %"record.default:Misaligned", ptr %10, i32 0, i32 1, !dbg !1289
  %typed.copy.leaf49 = load i64, ptr %typed.copy.src.field47, align 1, !dbg !1289
  store i64 %typed.copy.leaf49, ptr %typed.copy.dst.field48, align 1, !dbg !1289
  call void @probePack(ptr noalias writable sret(%"record.default:Misaligned") align 1 %11, ptr byval(%"record.default:Misaligned") align 1 %10), !dbg !1290
  %call.arg.cast51 = addrspacecast ptr %alloca50 to ptr addrspace(1), !dbg !1291
  call anyregcc void @llvm.cj.set.location(), !dbg !1291
  call void @"_CN7default3Duo6<init>Hv"(ptr addrspace(1) %call.arg.cast51, ptr addrspace(1) null, ptr @"default:Duo.ti"), !dbg !1291
  %typed.copy.src.field52 = getelementptr inbounds nuw %"record.default:Duo", ptr %alloca50, i32 0, i32 0, !dbg !1291
  %typed.copy.dst.field53 = getelementptr inbounds nuw %"record.default:Duo", ptr %12, i32 0, i32 0, !dbg !1291
  %typed.copy.leaf54 = load i64, ptr %typed.copy.src.field52, align 8, !dbg !1291
  store i64 %typed.copy.leaf54, ptr %typed.copy.dst.field53, align 8, !dbg !1291
  %typed.copy.src.field55 = getelementptr inbounds nuw %"record.default:Duo", ptr %alloca50, i32 0, i32 1, !dbg !1291
  %typed.copy.dst.field56 = getelementptr inbounds nuw %"record.default:Duo", ptr %12, i32 0, i32 1, !dbg !1291
  %typed.copy.leaf57 = load i64, ptr %typed.copy.src.field55, align 8, !dbg !1291
  store i64 %typed.copy.leaf57, ptr %typed.copy.dst.field56, align 8, !dbg !1291
  call void @llvm.memcpy.p0.p0.i64(ptr align 8 %arg.copy58, ptr align 8 %12, i64 16, i1 false), !dbg !1292
  %29 = getelementptr inbounds nuw { i64, i64 }, ptr %arg.copy58, i32 0, i32 0, !dbg !1292
  %30 = load i64, ptr %29, align 8, !dbg !1292
  %31 = getelementptr inbounds nuw { i64, i64 }, ptr %arg.copy58, i32 0, i32 1, !dbg !1292
  %32 = load i64, ptr %31, align 8, !dbg !1292
  %33 = call { i64, i64 } @probeDuo(i64 %30, i64 %32), !dbg !1292
  store { i64, i64 } %33, ptr %cffi59, align 8, !dbg !1292
  call void @llvm.memcpy.p0.p0.i64(ptr align 8 %13, ptr align 8 %cffi59, i64 16, i1 false), !dbg !1292
  %34 = call signext i8 @probeExt(i8 signext 1, i16 zeroext 2, i1 zeroext true), !dbg !1293
  %call.arg.cast61 = addrspacecast ptr %alloca60 to ptr addrspace(1), !dbg !1294
  call anyregcc void @llvm.cj.set.location(), !dbg !1294
  call void @"_CN7default3Duo6<init>Hv"(ptr addrspace(1) %call.arg.cast61, ptr addrspace(1) null, ptr @"default:Duo.ti"), !dbg !1294
  %typed.copy.src.field62 = getelementptr inbounds nuw %"record.default:Duo", ptr %alloca60, i32 0, i32 0, !dbg !1294
  %typed.copy.dst.field63 = getelementptr inbounds nuw %"record.default:Duo", ptr %14, i32 0, i32 0, !dbg !1294
  %typed.copy.leaf64 = load i64, ptr %typed.copy.src.field62, align 8, !dbg !1294
  store i64 %typed.copy.leaf64, ptr %typed.copy.dst.field63, align 8, !dbg !1294
  %typed.copy.src.field65 = getelementptr inbounds nuw %"record.default:Duo", ptr %alloca60, i32 0, i32 1, !dbg !1294
  %typed.copy.dst.field66 = getelementptr inbounds nuw %"record.default:Duo", ptr %14, i32 0, i32 1, !dbg !1294
  %typed.copy.leaf67 = load i64, ptr %typed.copy.src.field65, align 8, !dbg !1294
  store i64 %typed.copy.leaf67, ptr %typed.copy.dst.field66, align 8, !dbg !1294
  call void @probeSpill(i64 1, i64 2, i64 3, i64 4, i64 5, ptr byval(%"record.default:Duo") align 8 %14, i64 6), !dbg !1295
  ret void, !dbg !1296
}

declare ptr addrspace(1) @llvm.cj.malloc.object(ptr, i32)

; Function Attrs: nocallback nofree nosync nounwind willreturn memory(argmem: write)
declare void @llvm.memset.p0.i64(ptr writeonly captures(none), i8, i64, i1 immarg) #30

declare void @"_CNat5ArrayIG_E6<init>HlG_"(ptr addrspace(1), ptr addrspace(1), i64 noundef, ptr addrspace(1), ptr) #20 gc "cangjie"

declare ptr addrspace(1) @llvm.cj.alloca.generic(ptr, i32)

declare !cj.param.layouts !1297 void @_CNat5ArrayIG_EixHl(ptr noalias writable sret(ptr addrspace(1)), ptr readonly captures(none) dereferenceable(24), i64 noundef, ptr) #21 gc "cangjie"

define noundef i64 @_CN7default7throwerHl(i64 noundef %x) #21 gc "cangjie" personality ptr @"__cj_personality_v0$" !dbg !1298 {
allocas:
  %x.debug = alloca i64, align 8
  %alloca = alloca i64, align 8
  %string.literal = alloca %"record.std.core:String", align 8
  call void @llvm.cj.memset.p0(ptr align 8 %string.literal, i8 0, i64 16, i1 false)
  store %"record.std.core:String" zeroinitializer, ptr %string.literal, align 8
  br label %bb0

bb0:                                              ; preds = %allocas
  store i64 %x, ptr %x.debug, align 8
    #dbg_declare(ptr %x.debug, !1300, !DIExpression(), !1301)
  br label %bb1, !dbg !1302

bb1:                                              ; preds = %bb0
  %0 = load i64, ptr %x.debug, align 8, !dbg !1303
  %GT = icmp sgt i64 %0, 3, !dbg !1303
  br i1 %GT, label %bb3, label %bb2, !dbg !1304

bb3:                                              ; preds = %bb1
  %1 = call ptr addrspace(1) @llvm.cj.gcread.static.ref(ptr @.cjstring.backing), !dbg !1305
  %2 = getelementptr inbounds nuw %"record.std.core:String", ptr %string.literal, i32 0, i32 0, !dbg !1305
  store ptr addrspace(1) %1, ptr %2, align 8, !dbg !1305
  %3 = load i32, ptr getelementptr inbounds nuw (%"record.std.core:String", ptr @"$const_cjstring.5Fu3geEjStY", i32 0, i32 1), align 1, !dbg !1305
  %4 = getelementptr inbounds nuw %"record.std.core:String", ptr %string.literal, i32 0, i32 1, !dbg !1305
  store i32 %3, ptr %4, align 8, !dbg !1305
  %5 = getelementptr inbounds nuw %"record.std.core:String", ptr %string.literal, i32 0, i32 2, !dbg !1305
  store i32 4, ptr %5, align 4, !dbg !1305
  %class.alloc = call noalias ptr addrspace(1) @llvm.cj.malloc.object(ptr @"default:MyErr.ti", i32 56), !dbg !1306, !TrustedSize !6
  call anyregcc void @llvm.cj.set.location(), !dbg !1306
  %call = call ptr addrspace(1) @"_CN7default5MyErr6<init>HRNat6StringE"(ptr addrspace(1) %class.alloc, ptr %string.literal, ptr @"default:MyErr.ti"), !dbg !1306
  call void @llvm.cj.throw.exception(ptr addrspace(1) %call) #48, !dbg !1307
  unreachable, !dbg !1307

bb2:                                              ; preds = %bb1
  %6 = load i64, ptr %x.debug, align 8, !dbg !1308
  store i64 %6, ptr %alloca, align 8, !dbg !1308
  %7 = load i64, ptr %alloca, align 8, !dbg !1308
  ret i64 %7, !dbg !1308
}

declare i32 @abs(i32) #31

declare nonnull align 8 dereferenceable(40) ptr addrspace(1) @"_CNat13StringBuilder6<init>Hl"(ptr addrspace(1) nonnull align 8 dereferenceable(40), i64 noundef, ptr) #21 gc "cangjie"

declare !cj.param.layouts !1309 void @_CNat13StringBuilder6appendHRNat6StringE(ptr noalias writable sret(%Unit.Type), ptr addrspace(1) nonnull align 8 dereferenceable(40), ptr readonly captures(none), ptr) #21 gc "cangjie"

declare void @_CNat13StringBuilder6appendHl(ptr noalias writable sret(%Unit.Type), ptr addrspace(1) nonnull align 8 dereferenceable(40), i64 noundef, ptr) #21 gc "cangjie"

declare void @_CNat13StringBuilder6appendHi(ptr noalias writable sret(%Unit.Type), ptr addrspace(1) nonnull align 8 dereferenceable(40), i32 noundef, ptr) #21 gc "cangjie"

declare void @_CNat13StringBuilder8toStringHv(ptr noalias writable sret(%"record.std.core:String"), ptr addrspace(1), ptr) #21 gc "cangjie"

declare !cj.param.layouts !1170 void @_CNat7printlnHRNat6StringE(ptr noalias writable sret(%Unit.Type), ptr readonly captures(none)) #21 gc "cangjie"

; Function Attrs: nounwind
declare ptr @llvm.cj.get.exception.wrapper() #18

; Function Attrs: nounwind
declare ptr addrspace(1) @llvm.cj.post.throw.exception(ptr) #18

; Function Attrs: nounwind speculatable willreturn memory(none)
declare i1 @llvm.cj.is.subtype(ptr captures(none), ptr captures(none)) #32

define void @"_CN7default6Triple6<init>Hv"(ptr addrspace(1) noalias %this, ptr addrspace(1) %"$BP", ptr %outerTI) #20 gc "cangjie" personality ptr @"__cj_personality_v0$" !dbg !1310 {
allocas:
  %this.debug = alloca ptr, align 8
  br label %bb0

bb0:                                              ; preds = %allocas
  %addrspacecast = addrspacecast ptr addrspace(1) %this to ptr, !dbg !1320
  store ptr %addrspacecast, ptr %this.debug, align 8
    #dbg_declare(ptr %this.debug, !1318, !DIExpression(DW_OP_deref), !1321)
  %store.elem.addr = getelementptr inbounds nuw %"record.default:Triple", ptr addrspace(1) %this, i32 0, i32 0, !dbg !1322
  store double 1.000000e+00, ptr addrspace(1) %store.elem.addr, align 1, !dbg !1322
  %store.elem.addr1 = getelementptr inbounds nuw %"record.default:Triple", ptr addrspace(1) %this, i32 0, i32 1, !dbg !1323
  store double 2.000000e+00, ptr addrspace(1) %store.elem.addr1, align 1, !dbg !1323
  %store.elem.addr2 = getelementptr inbounds nuw %"record.default:Triple", ptr addrspace(1) %this, i32 0, i32 2, !dbg !1324
  store double 3.000000e+00, ptr addrspace(1) %store.elem.addr2, align 1, !dbg !1324
  br label %bb1, !dbg !1320

bb1:                                              ; preds = %bb0
  ret void, !dbg !1325
}

define noundef i8 @_CN7default7witnessHT1_hmENNY_7PayloadENNY_5MaybeE(ptr noalias %t, ptr noalias %p, ptr noalias %m) #21 gc "cangjie" personality ptr @"__cj_personality_v0$" !dbg !1326 !cj.param.layouts !1361 {
allocas:
  %t.debug = alloca ptr, align 8
  %p.debug = alloca ptr, align 8
  %m.debug = alloca ptr, align 8
  %alloca = alloca i8, align 1
  br label %bb0

bb0:                                              ; preds = %allocas
  store ptr %t, ptr %t.debug, align 8
    #dbg_declare(ptr %t.debug, !1355, !DIExpression(DW_OP_deref), !1362)
  store ptr %p, ptr %p.debug, align 8
    #dbg_declare(ptr %p.debug, !1357, !DIExpression(DW_OP_deref), !1363)
  store ptr %m, ptr %m.debug, align 8
    #dbg_declare(ptr %m.debug, !1359, !DIExpression(DW_OP_deref), !1364)
  br label %bb1, !dbg !1365

bb1:                                              ; preds = %bb0
  %field = getelementptr inbounds nuw %"Tuple<UInt8,UInt64>", ptr %t, i32 0, i32 0, !dbg !1366
  %0 = load i8, ptr %field, align 1, !dbg !1366
  store i8 %0, ptr %alloca, align 1
  %1 = load i8, ptr %alloca, align 1, !dbg !1366
  ret i8 %1, !dbg !1366
}

define void @"_CN7default8BigAlign6<init>Hv"(ptr addrspace(1) noalias %this, ptr addrspace(1) %"$BP", ptr %outerTI) #20 gc "cangjie" personality ptr @"__cj_personality_v0$" !dbg !1367 {
allocas:
  %this.debug = alloca ptr, align 8
  br label %bb0

bb0:                                              ; preds = %allocas
  %addrspacecast = addrspacecast ptr addrspace(1) %this to ptr, !dbg !1371
  store ptr %addrspacecast, ptr %this.debug, align 8
    #dbg_declare(ptr %this.debug, !1370, !DIExpression(DW_OP_deref), !1372)
  %store.elem.addr = getelementptr inbounds nuw %"record.default:BigAlign", ptr addrspace(1) %this, i32 0, i32 0, !dbg !1373
  store i8 0, ptr addrspace(1) %store.elem.addr, align 1, !dbg !1373
  br label %bb1, !dbg !1371

bb1:                                              ; preds = %bb0
  ret void, !dbg !1374
}

; Function Attrs: nounwind memory(argmem: readwrite)
declare void @llvm.cj.copy.no.ref.struct.i64(ptr writeonly captures(none), ptr readonly captures(none), i64) #33

declare { double, i32 } @probeMix(double, i32) #31

; Function Attrs: nocallback nofree nosync nounwind willreturn memory(argmem: readwrite)
declare void @llvm.memcpy.p0.p0.i64(ptr noalias writeonly captures(none), ptr noalias readonly captures(none), i64, i1 immarg) #34

declare void @probeHfa(ptr noalias writable sret(%"record.default:Triple") align 8, ptr byval(%"record.default:Triple") align 8) #31

declare i24 @probeOdd(i24) #31

declare i8 @probeAlign(i8) #31

declare void @probePack(ptr noalias writable sret(%"record.default:Misaligned") align 1, ptr byval(%"record.default:Misaligned") align 1) #31

declare { i64, i64 } @probeDuo(i64, i64) #31

declare signext i8 @probeExt(i8 signext, i16 zeroext, i1 zeroext) #31

declare void @probeSpill(i64, i64, i64, i64, i64, ptr byval(%"record.default:Duo") align 8, i64) #31

define internal void @"_CNat5ArrayIlE6<init>Hv"(ptr addrspace(1) noalias %this, ptr addrspace(1) %"$BP", ptr %outerTI) #20 gc "cangjie" personality ptr @"__cj_personality_v0$" !dbg !1375 {
allocas:
  %this.debug = alloca ptr, align 8
  br label %bb0

bb0:                                              ; preds = %allocas
    #dbg_declare(ptr null, !1393, !DIExpression(), !1396)
  %addrspacecast = addrspacecast ptr addrspace(1) %this to ptr, !dbg !1397
  store ptr %addrspacecast, ptr %this.debug, align 8
    #dbg_declare(ptr %this.debug, !1395, !DIExpression(DW_OP_deref), !1396)
  br label %bb1, !dbg !1397

bb1:                                              ; preds = %bb0
    #dbg_declare(ptr null, !1393, !DIExpression(), !1396)
  %store.elem.addr = getelementptr inbounds nuw %"record.std.core:Array<T>", ptr addrspace(1) %this, i32 0, i32 1, !dbg !1398
  store i64 0, ptr addrspace(1) %store.elem.addr, align 1, !dbg !1398
  %rawarray = call noalias ptr addrspace(1) @llvm.cj.malloc.array(ptr @"RawArray<Int64>.ti", i64 0, i64 8), !dbg !1399
  %store.elem.addr1 = getelementptr inbounds nuw %"record.std.core:Array<T>", ptr addrspace(1) %this, i32 0, i32 0, !dbg !1400
  call void (ptr addrspace(1), ptr addrspace(1), ptr addrspace(1), ...) @llvm.cj.gcwrite.ref(ptr addrspace(1) %rawarray, ptr addrspace(1) %"$BP", ptr addrspace(1) %store.elem.addr1, i32 1), !dbg !1400
  %store.elem.addr2 = getelementptr inbounds nuw %"record.std.core:Array<T>", ptr addrspace(1) %this, i32 0, i32 2, !dbg !1401
  store i64 0, ptr addrspace(1) %store.elem.addr2, align 1, !dbg !1401
  ret void, !dbg !1397
}

declare ptr addrspace(1) @llvm.cj.malloc.array(ptr, i64, i64)

define internal noundef i1 @_CNat5ArrayIlE7isLegalHll(ptr noalias readonly captures(none) dereferenceable(24) %this, i64 noundef %start_, i64 noundef %end_, ptr %outerTI) #21 gc "cangjie" personality ptr @"__cj_personality_v0$" !dbg !1402 !cj.param.layouts !1411 {
allocas:
  %this.debug = alloca ptr, align 8
  %start_.debug = alloca i64, align 8
  %end_.debug = alloca i64, align 8
  %alloca = alloca i1, align 1
  %alloca1 = alloca i1, align 1
  %alloca3 = alloca i1, align 1
  br label %bb0

bb0:                                              ; preds = %allocas
    #dbg_declare(ptr null, !1407, !DIExpression(), !1412)
  store ptr %this, ptr %this.debug, align 8
    #dbg_declare(ptr %this.debug, !1408, !DIExpression(DW_OP_deref), !1412)
  store i64 %start_, ptr %start_.debug, align 8
    #dbg_declare(ptr %start_.debug, !1409, !DIExpression(), !1413)
  store i64 %end_, ptr %end_.debug, align 8
    #dbg_declare(ptr %end_.debug, !1410, !DIExpression(), !1414)
  br label %bb1, !dbg !1415

bb1:                                              ; preds = %bb0
    #dbg_declare(ptr null, !1407, !DIExpression(), !1412)
  %0 = load i64, ptr %start_.debug, align 8, !dbg !1416
  %LE = icmp sle i64 0, %0, !dbg !1416
  br i1 %LE, label %bb2, label %bb3, !dbg !1416

bb2:                                              ; preds = %bb1
    #dbg_declare(ptr null, !1407, !DIExpression(), !1412)
  %1 = load i64, ptr %start_.debug, align 8, !dbg !1417
  %2 = load i64, ptr %end_.debug, align 8, !dbg !1417
  %LE2 = icmp sle i64 %1, %2, !dbg !1417
  store i1 %LE2, ptr %alloca1, align 1, !dbg !1417
  br label %bb4, !dbg !1416

bb4:                                              ; preds = %bb3, %bb2
    #dbg_declare(ptr null, !1407, !DIExpression(), !1412)
  %3 = load i1, ptr %alloca1, align 1, !dbg !1416
  br i1 %3, label %bb5, label %bb6, !dbg !1416

bb5:                                              ; preds = %bb4
    #dbg_declare(ptr null, !1407, !DIExpression(), !1412)
  %field = getelementptr inbounds nuw %"record.std.core:Array<T>", ptr %this, i32 0, i32 2, !dbg !1418
  %4 = load i64, ptr %field, align 1, !dbg !1418, !range !1419
  %5 = load i64, ptr %end_.debug, align 8, !dbg !1420
  %LE4 = icmp sle i64 %5, %4, !dbg !1420
  store i1 %LE4, ptr %alloca3, align 1, !dbg !1420
  br label %bb7, !dbg !1416

bb7:                                              ; preds = %bb6, %bb5
    #dbg_declare(ptr null, !1407, !DIExpression(), !1412)
  %6 = load i1, ptr %alloca3, align 1, !dbg !1416
  store i1 %6, ptr %alloca, align 1
  %7 = load i1, ptr %alloca, align 1, !dbg !1415
  ret i1 %7, !dbg !1415

bb6:                                              ; preds = %bb4
    #dbg_declare(ptr null, !1407, !DIExpression(), !1412)
  store i1 false, ptr %alloca3, align 1, !dbg !1416
  br label %bb7, !dbg !1416

bb3:                                              ; preds = %bb1
    #dbg_declare(ptr null, !1407, !DIExpression(), !1412)
  store i1 false, ptr %alloca1, align 1, !dbg !1416
  br label %bb4, !dbg !1416
}

define internal void @_CNat5ArrayIlE9normalizeHRNat5RangeIlE(ptr noalias writable sret(%"Tuple<Int64,Int64>") %0, ptr noalias readonly captures(none) dereferenceable(24) %this, ptr noalias readonly captures(none) %range, ptr %outerTI) #21 gc "cangjie" personality ptr @"__cj_personality_v0$" !dbg !1421 !cj.param.layouts !1964 {
allocas:
  %this.debug = alloca ptr, align 8
  %range.debug = alloca ptr, align 8
  %start = alloca i64, align 8
  %alloca = alloca i64, align 8
  %end = alloca i64, align 8
  %alloca3 = alloca i64, align 8
  %alloca7 = alloca i1, align 1
  %alloca9 = alloca i64, align 8
  %1 = alloca %"Tuple<Int64,Int64>", align 8
  call void @llvm.memset.p0.i64(ptr align 8 %1, i8 0, i64 16, i1 false)
  br label %bb0

bb0:                                              ; preds = %allocas
    #dbg_declare(ptr null, !1958, !DIExpression(), !1965)
  store ptr %this, ptr %this.debug, align 8
    #dbg_declare(ptr %this.debug, !1959, !DIExpression(DW_OP_deref), !1965)
  store ptr %range, ptr %range.debug, align 8
    #dbg_declare(ptr %range.debug, !1960, !DIExpression(DW_OP_deref), !1966)
  br label %bb1, !dbg !1967

bb1:                                              ; preds = %bb0
    #dbg_declare(ptr null, !1958, !DIExpression(), !1965)
    #dbg_declare(ptr %start, !1962, !DIExpression(), !1968)
  %field = getelementptr inbounds nuw %"record.std.core:Range<Int64>", ptr %range, i32 0, i32 3, !dbg !1969
  %2 = load i1, ptr %field, align 1, !dbg !1969
  br i1 %2, label %bb3, label %bb4, !dbg !1970

bb3:                                              ; preds = %bb1
    #dbg_declare(ptr null, !1958, !DIExpression(), !1965)
  %field1 = getelementptr inbounds nuw %"record.std.core:Range<Int64>", ptr %range, i32 0, i32 0, !dbg !1971
  %3 = load i64, ptr %field1, align 1, !dbg !1971
  store i64 %3, ptr %alloca, align 8, !dbg !1970
  br label %bb2, !dbg !1967

bb2:                                              ; preds = %bb4, %bb3
    #dbg_declare(ptr null, !1958, !DIExpression(), !1965)
  %4 = load i64, ptr %alloca, align 8, !dbg !1970
  store i64 %4, ptr %start, align 8, !dbg !1968
    #dbg_declare(ptr %end, !1963, !DIExpression(), !1972)
  %field4 = getelementptr inbounds nuw %"record.std.core:Range<Int64>", ptr %range, i32 0, i32 4, !dbg !1973
  %5 = load i1, ptr %field4, align 1, !dbg !1973
  br i1 %5, label %bb6, label %bb7, !dbg !1974

bb6:                                              ; preds = %bb2
    #dbg_declare(ptr null, !1958, !DIExpression(), !1965)
  %field5 = getelementptr inbounds nuw %"record.std.core:Range<Int64>", ptr %range, i32 0, i32 1, !dbg !1975
  %6 = load i64, ptr %field5, align 1, !dbg !1975
  store i64 %6, ptr %alloca3, align 8, !dbg !1974
  br label %bb5, !dbg !1967

bb5:                                              ; preds = %bb7, %bb6
    #dbg_declare(ptr null, !1958, !DIExpression(), !1965)
  %7 = load i64, ptr %alloca3, align 8, !dbg !1974
  store i64 %7, ptr %end, align 8, !dbg !1972
  %field6 = getelementptr inbounds nuw %"record.std.core:Range<Int64>", ptr %range, i32 0, i32 5, !dbg !1976
  %8 = load i1, ptr %field6, align 1, !dbg !1976
  br i1 %8, label %bb8, label %bb9, !dbg !1976

bb8:                                              ; preds = %bb5
    #dbg_declare(ptr null, !1958, !DIExpression(), !1965)
  %field8 = getelementptr inbounds nuw %"record.std.core:Range<Int64>", ptr %range, i32 0, i32 4, !dbg !1977
  %9 = load i1, ptr %field8, align 1, !dbg !1977
  store i1 %9, ptr %alloca7, align 1, !dbg !1977
  br label %bb10, !dbg !1976

bb10:                                             ; preds = %bb9, %bb8
    #dbg_declare(ptr null, !1958, !DIExpression(), !1965)
  %10 = load i1, ptr %alloca7, align 1, !dbg !1976
  br i1 %10, label %bb12, label %bb11, !dbg !1978

bb12:                                             ; preds = %bb10
    #dbg_declare(ptr null, !1958, !DIExpression(), !1965)
  %11 = load i64, ptr %end, align 8, !dbg !1967
  %field10 = getelementptr inbounds nuw %"record.std.core:Range<Int64>", ptr %range, i32 0, i32 2, !dbg !1979
  %12 = load i64, ptr %field10, align 1, !dbg !1979
  %GT = icmp sgt i64 %12, 0, !dbg !1979
  br i1 %GT, label %bb14, label %bb15, !dbg !1980

bb14:                                             ; preds = %bb12
    #dbg_declare(ptr null, !1958, !DIExpression(), !1965)
  store i64 1, ptr %alloca9, align 8, !dbg !1980
  br label %bb13, !dbg !1967

bb13:                                             ; preds = %bb15, %bb14
    #dbg_declare(ptr null, !1958, !DIExpression(), !1965)
  %13 = load i64, ptr %alloca9, align 8, !dbg !1980
  %Add = add i64 %11, %13, !dbg !1981
  store i64 %Add, ptr %end, align 8
  br label %bb11, !dbg !1967

bb11:                                             ; preds = %bb13, %bb10
    #dbg_declare(ptr null, !1958, !DIExpression(), !1965)
  %14 = load i64, ptr %start, align 8, !dbg !1982
  %15 = load i64, ptr %end, align 8, !dbg !1983
  %16 = getelementptr inbounds nuw %"Tuple<Int64,Int64>", ptr %1, i32 0, i32 0, !dbg !1984
  store i64 %14, ptr %16, align 8, !dbg !1984
  %17 = getelementptr inbounds nuw %"Tuple<Int64,Int64>", ptr %1, i32 0, i32 1, !dbg !1984
  store i64 %15, ptr %17, align 8, !dbg !1984
  call void @llvm.cj.copy.no.ref.struct.i64(ptr %0, ptr %1, i64 16), !AggType !1985
  ret void, !dbg !1967

bb15:                                             ; preds = %bb12
    #dbg_declare(ptr null, !1958, !DIExpression(), !1965)
  store i64 -1, ptr %alloca9, align 8, !dbg !1980
  br label %bb13, !dbg !1967

bb9:                                              ; preds = %bb5
    #dbg_declare(ptr null, !1958, !DIExpression(), !1965)
  store i1 false, ptr %alloca7, align 1, !dbg !1976
  br label %bb10, !dbg !1976

bb7:                                              ; preds = %bb2
    #dbg_declare(ptr null, !1958, !DIExpression(), !1965)
  %field11 = getelementptr inbounds nuw %"record.std.core:Array<T>", ptr %this, i32 0, i32 2, !dbg !1986
  %18 = load i64, ptr %field11, align 1, !dbg !1986, !range !1419
  store i64 %18, ptr %alloca3, align 8, !dbg !1974
  br label %bb5, !dbg !1967

bb4:                                              ; preds = %bb1
    #dbg_declare(ptr null, !1958, !DIExpression(), !1965)
  store i64 0, ptr %alloca, align 8, !dbg !1970
  br label %bb2, !dbg !1967
}

define internal noundef i64 @"_CNat5RangeIlE4lastHv$withoutTI"(ptr noalias readonly captures(none) %this, ptr %outerTI) #35 gc "cangjie" personality ptr @"__cj_personality_v0$" !dbg !1987 !cj.param.layouts !2000 {
allocas:
  %this.debug = alloca ptr, align 8
  %alloca = alloca i64, align 8
  %alloca1 = alloca i1, align 1
  %alloca4 = alloca %"Tuple<Int64,Int64,Int64>", align 8
  call void @llvm.memset.p0.i64(ptr align 8 %alloca4, i8 0, i64 24, i1 false)
  %0 = alloca %"Tuple<Int64,Int64,Int64>", align 8
  call void @llvm.memset.p0.i64(ptr align 8 %0, i8 0, i64 24, i1 false)
  %1 = alloca %"Tuple<Int64,Int64,Int64>", align 8
  %lower = alloca i64, align 8
  %upper = alloca i64, align 8
  %absStep = alloca i64, align 8
  %gap = alloca i64, align 8
  %rem = alloca i64, align 8
  %alloca23 = alloca i64, align 8
  %2 = alloca %"Tuple<Int64,Int64,Int64>", align 8
  call void @llvm.memset.p0.i64(ptr align 8 %2, i8 0, i64 24, i1 false)
  br label %bb0

bb0:                                              ; preds = %allocas
    #dbg_declare(ptr null, !1992, !DIExpression(), !2001)
  store ptr %this, ptr %this.debug, align 8
    #dbg_declare(ptr %this.debug, !1993, !DIExpression(DW_OP_deref), !2001)
  br label %bb1, !dbg !2002

bb1:                                              ; preds = %bb0
    #dbg_declare(ptr null, !1992, !DIExpression(), !2001)
  %field = getelementptr inbounds nuw %"record.std.core:Range<Int64>", ptr %this, i32 0, i32 2, !dbg !2003
  %3 = load i64, ptr %field, align 1, !dbg !2003
  %NotEqual = icmp ne i64 %3, 1, !dbg !2003
  br i1 %NotEqual, label %bb2, label %bb3, !dbg !2003

bb2:                                              ; preds = %bb1
    #dbg_declare(ptr null, !1992, !DIExpression(), !2001)
  %field2 = getelementptr inbounds nuw %"record.std.core:Range<Int64>", ptr %this, i32 0, i32 2, !dbg !2004
  %4 = load i64, ptr %field2, align 1, !dbg !2004
  %NotEqual3 = icmp ne i64 %4, -1, !dbg !2004
  store i1 %NotEqual3, ptr %alloca1, align 1, !dbg !2004
  br label %bb4, !dbg !2003

bb4:                                              ; preds = %bb3, %bb2
    #dbg_declare(ptr null, !1992, !DIExpression(), !2001)
  %5 = load i1, ptr %alloca1, align 1, !dbg !2003
  br i1 %5, label %bb6, label %bb5, !dbg !2005

bb6:                                              ; preds = %bb4
    #dbg_declare(ptr null, !1992, !DIExpression(), !2001)
  %field5 = getelementptr inbounds nuw %"record.std.core:Range<Int64>", ptr %this, i32 0, i32 2, !dbg !2006
  %6 = load i64, ptr %field5, align 1, !dbg !2006
  %GT = icmp sgt i64 %6, 0, !dbg !2006
  br i1 %GT, label %bb8, label %bb9, !dbg !2007

bb8:                                              ; preds = %bb6
    #dbg_declare(ptr null, !1992, !DIExpression(), !2001)
  %field6 = getelementptr inbounds nuw %"record.std.core:Range<Int64>", ptr %this, i32 0, i32 0, !dbg !2008
  %7 = load i64, ptr %field6, align 1, !dbg !2008
  %field7 = getelementptr inbounds nuw %"record.std.core:Range<Int64>", ptr %this, i32 0, i32 1, !dbg !2009
  %8 = load i64, ptr %field7, align 1, !dbg !2009
  %field8 = getelementptr inbounds nuw %"record.std.core:Range<Int64>", ptr %this, i32 0, i32 2, !dbg !2010
  %9 = load i64, ptr %field8, align 1, !dbg !2010
  %10 = getelementptr inbounds nuw %"Tuple<Int64,Int64,Int64>", ptr %0, i32 0, i32 0, !dbg !2011
  store i64 %7, ptr %10, align 8, !dbg !2011
  %11 = getelementptr inbounds nuw %"Tuple<Int64,Int64,Int64>", ptr %0, i32 0, i32 1, !dbg !2011
  store i64 %8, ptr %11, align 8, !dbg !2011
  %12 = getelementptr inbounds nuw %"Tuple<Int64,Int64,Int64>", ptr %0, i32 0, i32 2, !dbg !2011
  store i64 %9, ptr %12, align 8, !dbg !2011
  call void @llvm.cj.copy.no.ref.struct.i64(ptr %alloca4, ptr %0, i64 24), !dbg !2007, !AggType !2012
  br label %bb7, !dbg !2002

bb7:                                              ; preds = %bb9, %bb8
    #dbg_declare(ptr null, !1992, !DIExpression(), !2001)
  call void @llvm.cj.copy.no.ref.struct.i64(ptr %1, ptr %alloca4, i64 24), !dbg !2007, !AggType !2012
  %field9 = getelementptr inbounds nuw %"Tuple<Int64,Int64,Int64>", ptr %1, i32 0, i32 0, !dbg !2002
  %13 = load i64, ptr %field9, align 8, !dbg !2002
    #dbg_declare(ptr %lower, !1994, !DIExpression(), !2013)
  store i64 %13, ptr %lower, align 8, !dbg !2013
  %field11 = getelementptr inbounds nuw %"Tuple<Int64,Int64,Int64>", ptr %1, i32 0, i32 1, !dbg !2002
  %14 = load i64, ptr %field11, align 8, !dbg !2002
    #dbg_declare(ptr %upper, !1995, !DIExpression(), !2014)
  store i64 %14, ptr %upper, align 8, !dbg !2014
  %field13 = getelementptr inbounds nuw %"Tuple<Int64,Int64,Int64>", ptr %1, i32 0, i32 2, !dbg !2002
  %15 = load i64, ptr %field13, align 8, !dbg !2002
    #dbg_declare(ptr %absStep, !1996, !DIExpression(), !2015)
  store i64 %15, ptr %absStep, align 8, !dbg !2015
    #dbg_declare(ptr %gap, !1997, !DIExpression(), !2016)
  %16 = load i64, ptr %upper, align 8, !dbg !2017
  %17 = load i64, ptr %lower, align 8, !dbg !2018
  %Sub = sub i64 %16, %17, !dbg !2017
  store i64 %Sub, ptr %gap, align 8, !dbg !2016
    #dbg_declare(ptr %rem, !1999, !DIExpression(), !2019)
  %18 = load i64, ptr %gap, align 8, !dbg !2020
  %19 = load i64, ptr %absStep, align 8, !dbg !2021
  %div.zero = icmp eq i64 %19, 0, !dbg !2020
  br i1 %div.zero, label %divisorIs0, label %divisorIsNot0, !dbg !2020, !prof !1085

divisorIs0:                                       ; preds = %bb7
  call void @"rt$CreateArithmeticException_msg.cold.$const_cjstring.c-J6RJj+YQj"(), !dbg !2020
  unreachable, !dbg !2020

divisorIsNot0:                                    ; preds = %bb7
  %mod = urem i64 %18, %19, !dbg !2020
  store i64 %mod, ptr %rem, align 8, !dbg !2019
  %20 = load i64, ptr %rem, align 8, !dbg !2022
  %NotEqual17 = icmp ne i64 %20, 0, !dbg !2022
  br i1 %NotEqual17, label %bb11, label %bb10, !dbg !2023

bb11:                                             ; preds = %divisorIsNot0
    #dbg_declare(ptr null, !1992, !DIExpression(), !2001)
  %field18 = getelementptr inbounds nuw %"record.std.core:Range<Int64>", ptr %this, i32 0, i32 2, !dbg !2024
  %21 = load i64, ptr %field18, align 1, !dbg !2024
  %GT19 = icmp sgt i64 %21, 0, !dbg !2024
  br i1 %GT19, label %bb13, label %bb15, !dbg !2025

bb13:                                             ; preds = %bb11
    #dbg_declare(ptr null, !1992, !DIExpression(), !2001)
  %field20 = getelementptr inbounds nuw %"record.std.core:Range<Int64>", ptr %this, i32 0, i32 1, !dbg !2026
  %22 = load i64, ptr %field20, align 1, !dbg !2026
  %23 = load i64, ptr %rem, align 8, !dbg !2027
  %Neg = sub i64 0, %23, !dbg !2028
  %Add = add i64 %22, %Neg, !dbg !2026
  store i64 %Add, ptr %alloca, align 8
  %24 = load i64, ptr %alloca, align 8, !dbg !2002
  ret i64 %24, !dbg !2002

bb15:                                             ; preds = %bb11
    #dbg_declare(ptr null, !1992, !DIExpression(), !2001)
  %field21 = getelementptr inbounds nuw %"record.std.core:Range<Int64>", ptr %this, i32 0, i32 1, !dbg !2029
  %25 = load i64, ptr %field21, align 1, !dbg !2029
  %26 = load i64, ptr %rem, align 8, !dbg !2030
  %Add22 = add i64 %25, %26, !dbg !2029
  store i64 %Add22, ptr %alloca, align 8
  %27 = load i64, ptr %alloca, align 8, !dbg !2002
  ret i64 %27, !dbg !2002

bb10:                                             ; preds = %divisorIsNot0
    #dbg_declare(ptr null, !1992, !DIExpression(), !2001)
  br label %bb5, !dbg !2002

bb5:                                              ; preds = %bb10, %bb4
    #dbg_declare(ptr null, !1992, !DIExpression(), !2001)
  %field24 = getelementptr inbounds nuw %"record.std.core:Range<Int64>", ptr %this, i32 0, i32 5, !dbg !2031
  %28 = load i1, ptr %field24, align 1, !dbg !2031
  br i1 %28, label %bb18, label %bb19, !dbg !2032

bb18:                                             ; preds = %bb5
    #dbg_declare(ptr null, !1992, !DIExpression(), !2001)
  %field25 = getelementptr inbounds nuw %"record.std.core:Range<Int64>", ptr %this, i32 0, i32 1, !dbg !2033
  %29 = load i64, ptr %field25, align 1, !dbg !2033
  store i64 %29, ptr %alloca23, align 8, !dbg !2032
  br label %bb17, !dbg !2002

bb17:                                             ; preds = %bb19, %bb18
    #dbg_declare(ptr null, !1992, !DIExpression(), !2001)
  %30 = load i64, ptr %alloca23, align 8, !dbg !2032
  store i64 %30, ptr %alloca, align 8
  %31 = load i64, ptr %alloca, align 8, !dbg !2002
  ret i64 %31, !dbg !2002

bb19:                                             ; preds = %bb5
    #dbg_declare(ptr null, !1992, !DIExpression(), !2001)
  %field26 = getelementptr inbounds nuw %"record.std.core:Range<Int64>", ptr %this, i32 0, i32 1, !dbg !2034
  %32 = load i64, ptr %field26, align 1, !dbg !2034
  %field27 = getelementptr inbounds nuw %"record.std.core:Range<Int64>", ptr %this, i32 0, i32 2, !dbg !2035
  %33 = load i64, ptr %field27, align 1, !dbg !2035
  %Neg28 = sub i64 0, %33, !dbg !2036
  %Add29 = add i64 %32, %Neg28, !dbg !2034
  store i64 %Add29, ptr %alloca23, align 8, !dbg !2032
  br label %bb17, !dbg !2002

bb9:                                              ; preds = %bb6
    #dbg_declare(ptr null, !1992, !DIExpression(), !2001)
  %field30 = getelementptr inbounds nuw %"record.std.core:Range<Int64>", ptr %this, i32 0, i32 1, !dbg !2037
  %34 = load i64, ptr %field30, align 1, !dbg !2037
  %field31 = getelementptr inbounds nuw %"record.std.core:Range<Int64>", ptr %this, i32 0, i32 0, !dbg !2038
  %35 = load i64, ptr %field31, align 1, !dbg !2038
  %field32 = getelementptr inbounds nuw %"record.std.core:Range<Int64>", ptr %this, i32 0, i32 2, !dbg !2039
  %36 = load i64, ptr %field32, align 1, !dbg !2039
  %Neg33 = sub i64 0, %36, !dbg !2040
  %37 = getelementptr inbounds nuw %"Tuple<Int64,Int64,Int64>", ptr %2, i32 0, i32 0, !dbg !2041
  store i64 %34, ptr %37, align 8, !dbg !2041
  %38 = getelementptr inbounds nuw %"Tuple<Int64,Int64,Int64>", ptr %2, i32 0, i32 1, !dbg !2041
  store i64 %35, ptr %38, align 8, !dbg !2041
  %39 = getelementptr inbounds nuw %"Tuple<Int64,Int64,Int64>", ptr %2, i32 0, i32 2, !dbg !2041
  store i64 %Neg33, ptr %39, align 8, !dbg !2041
  call void @llvm.cj.copy.no.ref.struct.i64(ptr %alloca4, ptr %2, i64 24), !dbg !2007, !AggType !2012
  br label %bb7, !dbg !2002

bb3:                                              ; preds = %bb1
    #dbg_declare(ptr null, !1992, !DIExpression(), !2001)
  store i1 false, ptr %alloca1, align 1, !dbg !2003
  br label %bb4, !dbg !2003
}

define internal i64 @_CNat5RangeIlE4lastHv(ptr addrspace(1) %this.withTI, ptr %0) #21 gc "cangjie" personality ptr @"__cj_personality_v0$" {
allocas:
  %1 = alloca %"record.std.core:Range<Int64>", align 8
  br label %entry

entry:                                            ; preds = %allocas
  %obj.payload = getelementptr ptr, ptr addrspace(1) %this.withTI, i32 1
  call void @llvm.cj.gcread.generic.payload(ptr %1, ptr addrspace(1) %this.withTI, i32 32)
  %2 = call i64 @"_CNat5RangeIlE4lastHv$withoutTI"(ptr %1, ptr %0)
  ret i64 %2
}

; Function Attrs: nounwind willreturn memory(argmem: readwrite)
declare void @llvm.cj.gcread.generic.payload(ptr noalias captures(none), ptr addrspace(1) readonly captures(none), i32) #22

; Function Attrs: cold minsize noinline noreturn optsize
define internal void @"rt$CreateArithmeticException_msg.cold.$const_cjstring.c-J6RJj+YQj"() #25 gc "cangjie" personality ptr @"__cj_personality_v0$" {
allocas:
  %string.literal = alloca %"record.std.core:String", align 8
  call void @llvm.cj.memset.p0(ptr align 8 %string.literal, i8 0, i64 16, i1 false)
  store %"record.std.core:String" zeroinitializer, ptr %string.literal, align 8
  br label %entry

entry:                                            ; preds = %allocas
  %0 = call ptr addrspace(1) @llvm.cj.gcread.static.ref(ptr @.cjstring.backing)
  %1 = getelementptr inbounds nuw %"record.std.core:String", ptr %string.literal, i32 0, i32 0
  store ptr addrspace(1) %0, ptr %1, align 8
  %2 = load i32, ptr getelementptr inbounds nuw (%"record.std.core:String", ptr @"$const_cjstring.c-J6RJj+YQj", i32 0, i32 1), align 1
  %3 = getelementptr inbounds nuw %"record.std.core:String", ptr %string.literal, i32 0, i32 1
  store i32 %2, ptr %3, align 8
  %4 = getelementptr inbounds nuw %"record.std.core:String", ptr %string.literal, i32 0, i32 2
  store i32 16, ptr %4, align 4
  %exception = call ptr addrspace(1) @"rt$CreateArithmeticException_msg"(ptr %string.literal)
  call void @llvm.cj.throw.exception(ptr addrspace(1) %exception) #48
  unreachable
}

; Function Attrs: noinline
declare !cj.param.layouts !1089 align 8 ptr addrspace(1) @"rt$CreateArithmeticException_msg"(ptr readonly captures(none)) #27 gc "cangjie"

define internal void @"_CNat5RangeIlE6<init>Hlllbbb$withoutTI"(ptr addrspace(1) noalias %this, ptr addrspace(1) %"$BP", i64 noundef %start, i64 noundef %end, i64 noundef %step, i1 noundef %hasStart, i1 noundef %hasEnd, i1 noundef %isClosed, ptr %outerTI) #36 gc "cangjie" personality ptr @"__cj_personality_v0$" !dbg !2042 {
allocas:
  %this.debug = alloca ptr, align 8
  %start.debug = alloca i64, align 8
  %end.debug = alloca i64, align 8
  %step.debug = alloca i64, align 8
  %hasStart.debug = alloca i1, align 1
  %hasEnd.debug = alloca i1, align 1
  %isClosed.debug = alloca i1, align 1
  %string.literal = alloca %"record.std.core:String", align 8
  call void @llvm.cj.memset.p0(ptr align 8 %string.literal, i8 0, i64 16, i1 false)
  store %"record.std.core:String" zeroinitializer, ptr %string.literal, align 8
  br label %bb0

bb0:                                              ; preds = %allocas
    #dbg_declare(ptr null, !2047, !DIExpression(), !2055)
  %addrspacecast = addrspacecast ptr addrspace(1) %this to ptr, !dbg !2056
  store ptr %addrspacecast, ptr %this.debug, align 8
    #dbg_declare(ptr %this.debug, !2048, !DIExpression(DW_OP_deref), !2055)
  store i64 %start, ptr %start.debug, align 8
    #dbg_declare(ptr %start.debug, !2049, !DIExpression(), !2057)
  store i64 %end, ptr %end.debug, align 8
    #dbg_declare(ptr %end.debug, !2050, !DIExpression(), !2058)
  store i64 %step, ptr %step.debug, align 8
    #dbg_declare(ptr %step.debug, !2051, !DIExpression(), !2059)
  store i1 %hasStart, ptr %hasStart.debug, align 1
    #dbg_declare(ptr %hasStart.debug, !2052, !DIExpression(), !2060)
  store i1 %hasEnd, ptr %hasEnd.debug, align 1
    #dbg_declare(ptr %hasEnd.debug, !2053, !DIExpression(), !2061)
  store i1 %isClosed, ptr %isClosed.debug, align 1
    #dbg_declare(ptr %isClosed.debug, !2054, !DIExpression(), !2062)
  br label %bb1, !dbg !2056

bb1:                                              ; preds = %bb0
    #dbg_declare(ptr null, !2047, !DIExpression(), !2055)
  %0 = load i64, ptr %step.debug, align 8, !dbg !2063
  %Equal = icmp eq i64 %0, 0, !dbg !2063
  br i1 %Equal, label %bb3, label %bb2, !dbg !2064

bb3:                                              ; preds = %bb1
    #dbg_declare(ptr null, !2047, !DIExpression(), !2055)
  %1 = call ptr addrspace(1) @llvm.cj.gcread.static.ref(ptr @.cjstring.backing), !dbg !2065
  %2 = getelementptr inbounds nuw %"record.std.core:String", ptr %string.literal, i32 0, i32 0, !dbg !2065
  store ptr addrspace(1) %1, ptr %2, align 8, !dbg !2065
  %3 = load i32, ptr getelementptr inbounds nuw (%"record.std.core:String", ptr @"$const_cjstring.6L74QkhzLlH", i32 0, i32 1), align 1, !dbg !2065
  %4 = getelementptr inbounds nuw %"record.std.core:String", ptr %string.literal, i32 0, i32 1, !dbg !2065
  store i32 %3, ptr %4, align 8, !dbg !2065
  %5 = getelementptr inbounds nuw %"record.std.core:String", ptr %string.literal, i32 0, i32 2, !dbg !2065
  store i32 42, ptr %5, align 4, !dbg !2065
  %class.alloc = call noalias ptr addrspace(1) @llvm.cj.malloc.object(ptr @"std.core:IllegalArgumentException.ti", i32 56), !dbg !2066
  call anyregcc void @llvm.cj.set.location(), !dbg !2066
  %call = call ptr addrspace(1) @"_CNat24IllegalArgumentException6<init>HRNat6StringE"(ptr addrspace(1) %class.alloc, ptr %string.literal, ptr @"std.core:IllegalArgumentException.ti"), !dbg !2066
  call void @llvm.cj.throw.exception(ptr addrspace(1) %call) #48, !dbg !2067
  unreachable, !dbg !2067

bb2:                                              ; preds = %bb1
    #dbg_declare(ptr null, !2047, !DIExpression(), !2055)
  %6 = load i64, ptr %start.debug, align 8, !dbg !2068
  %store.elem.addr = getelementptr inbounds nuw %"record.std.core:Range<Int64>", ptr addrspace(1) %this, i32 0, i32 0, !dbg !2068
  store i64 %6, ptr addrspace(1) %store.elem.addr, align 1, !dbg !2068
  %7 = load i64, ptr %end.debug, align 8, !dbg !2069
  %store.elem.addr1 = getelementptr inbounds nuw %"record.std.core:Range<Int64>", ptr addrspace(1) %this, i32 0, i32 1, !dbg !2069
  store i64 %7, ptr addrspace(1) %store.elem.addr1, align 1, !dbg !2069
  %8 = load i64, ptr %step.debug, align 8, !dbg !2070
  %store.elem.addr2 = getelementptr inbounds nuw %"record.std.core:Range<Int64>", ptr addrspace(1) %this, i32 0, i32 2, !dbg !2070
  store i64 %8, ptr addrspace(1) %store.elem.addr2, align 1, !dbg !2070
  %9 = load i1, ptr %hasStart.debug, align 1, !dbg !2071
  %store.elem.addr3 = getelementptr inbounds nuw %"record.std.core:Range<Int64>", ptr addrspace(1) %this, i32 0, i32 3, !dbg !2071
  store i1 %9, ptr addrspace(1) %store.elem.addr3, align 1, !dbg !2071
  %10 = load i1, ptr %hasEnd.debug, align 1, !dbg !2072
  %store.elem.addr4 = getelementptr inbounds nuw %"record.std.core:Range<Int64>", ptr addrspace(1) %this, i32 0, i32 4, !dbg !2072
  store i1 %10, ptr addrspace(1) %store.elem.addr4, align 1, !dbg !2072
  %11 = load i1, ptr %isClosed.debug, align 1, !dbg !2073
  %store.elem.addr5 = getelementptr inbounds nuw %"record.std.core:Range<Int64>", ptr addrspace(1) %this, i32 0, i32 5, !dbg !2073
  store i1 %11, ptr addrspace(1) %store.elem.addr5, align 1, !dbg !2073
  ret void, !dbg !2056
}

define internal void @"_CNat5RangeIlE6<init>Hlllbbb"(ptr addrspace(1) %this.withTI, i64 %0, i64 %1, i64 %2, i1 %3, i1 %4, i1 %5, ptr %6) #21 gc "cangjie" personality ptr @"__cj_personality_v0$" {
allocas:
  br label %entry

entry:                                            ; preds = %allocas
  %obj.payload = getelementptr ptr, ptr addrspace(1) %this.withTI, i32 1
  call void @"_CNat5RangeIlE6<init>Hlllbbb$withoutTI"(ptr addrspace(1) %obj.payload, ptr addrspace(1) %this.withTI, i64 %0, i64 %1, i64 %2, i1 %3, i1 %4, i1 %5, ptr %6)
  ret void
}

declare !cj.param.layouts !1170 nonnull align 8 dereferenceable(64) ptr addrspace(1) @"_CNat24IllegalArgumentException6<init>HRNat6StringE"(ptr addrspace(1) nonnull align 8 dereferenceable(64), ptr readonly captures(none), ptr) #21 gc "cangjie"

define internal noundef i1 @"_CNat5RangeIlE7isEmptyHv$withoutTI"(ptr noalias readonly captures(none) %this, ptr %outerTI) #35 gc "cangjie" personality ptr @"__cj_personality_v0$" !dbg !2074 !cj.param.layouts !2000 {
allocas:
  %this.debug = alloca ptr, align 8
  %alloca = alloca i1, align 1
  br label %bb0

bb0:                                              ; preds = %allocas
    #dbg_declare(ptr null, !2079, !DIExpression(), !2081)
  store ptr %this, ptr %this.debug, align 8
    #dbg_declare(ptr %this.debug, !2080, !DIExpression(DW_OP_deref), !2081)
  br label %bb1, !dbg !2082

bb1:                                              ; preds = %bb0
    #dbg_declare(ptr null, !2079, !DIExpression(), !2081)
  %field = getelementptr inbounds nuw %"record.std.core:Range<Int64>", ptr %this, i32 0, i32 5, !dbg !2083
  %0 = load i1, ptr %field, align 1, !dbg !2083
  br i1 %0, label %bb3, label %bb8, !dbg !2084

bb3:                                              ; preds = %bb1
    #dbg_declare(ptr null, !2079, !DIExpression(), !2081)
  %field1 = getelementptr inbounds nuw %"record.std.core:Range<Int64>", ptr %this, i32 0, i32 2, !dbg !2085
  %1 = load i64, ptr %field1, align 1, !dbg !2085
  %GT = icmp sgt i64 %1, 0, !dbg !2085
  br i1 %GT, label %bb5, label %bb4, !dbg !2086

bb5:                                              ; preds = %bb3
    #dbg_declare(ptr null, !2079, !DIExpression(), !2081)
  %field2 = getelementptr inbounds nuw %"record.std.core:Range<Int64>", ptr %this, i32 0, i32 0, !dbg !2087
  %2 = load i64, ptr %field2, align 1, !dbg !2087
  %field3 = getelementptr inbounds nuw %"record.std.core:Range<Int64>", ptr %this, i32 0, i32 1, !dbg !2088
  %3 = load i64, ptr %field3, align 1, !dbg !2088
  %GT4 = icmp sgt i64 %2, %3, !dbg !2087
  store i1 %GT4, ptr %alloca, align 1
  %4 = load i1, ptr %alloca, align 1, !dbg !2082
  ret i1 %4, !dbg !2082

bb4:                                              ; preds = %bb3
    #dbg_declare(ptr null, !2079, !DIExpression(), !2081)
  %field5 = getelementptr inbounds nuw %"record.std.core:Range<Int64>", ptr %this, i32 0, i32 0, !dbg !2089
  %5 = load i64, ptr %field5, align 1, !dbg !2089
  %field6 = getelementptr inbounds nuw %"record.std.core:Range<Int64>", ptr %this, i32 0, i32 1, !dbg !2090
  %6 = load i64, ptr %field6, align 1, !dbg !2090
  %LT = icmp slt i64 %5, %6, !dbg !2089
  store i1 %LT, ptr %alloca, align 1
  %7 = load i1, ptr %alloca, align 1, !dbg !2082
  ret i1 %7, !dbg !2082

bb8:                                              ; preds = %bb1
    #dbg_declare(ptr null, !2079, !DIExpression(), !2081)
  %field7 = getelementptr inbounds nuw %"record.std.core:Range<Int64>", ptr %this, i32 0, i32 2, !dbg !2091
  %8 = load i64, ptr %field7, align 1, !dbg !2091
  %GT8 = icmp sgt i64 %8, 0, !dbg !2091
  br i1 %GT8, label %bb10, label %bb9, !dbg !2092

bb10:                                             ; preds = %bb8
    #dbg_declare(ptr null, !2079, !DIExpression(), !2081)
  %field9 = getelementptr inbounds nuw %"record.std.core:Range<Int64>", ptr %this, i32 0, i32 0, !dbg !2093
  %9 = load i64, ptr %field9, align 1, !dbg !2093
  %field10 = getelementptr inbounds nuw %"record.std.core:Range<Int64>", ptr %this, i32 0, i32 1, !dbg !2094
  %10 = load i64, ptr %field10, align 1, !dbg !2094
  %GE = icmp sge i64 %9, %10, !dbg !2093
  store i1 %GE, ptr %alloca, align 1
  %11 = load i1, ptr %alloca, align 1, !dbg !2082
  ret i1 %11, !dbg !2082

bb9:                                              ; preds = %bb8
    #dbg_declare(ptr null, !2079, !DIExpression(), !2081)
  %field11 = getelementptr inbounds nuw %"record.std.core:Range<Int64>", ptr %this, i32 0, i32 0, !dbg !2095
  %12 = load i64, ptr %field11, align 1, !dbg !2095
  %field12 = getelementptr inbounds nuw %"record.std.core:Range<Int64>", ptr %this, i32 0, i32 1, !dbg !2096
  %13 = load i64, ptr %field12, align 1, !dbg !2096
  %LE = icmp sle i64 %12, %13, !dbg !2095
  store i1 %LE, ptr %alloca, align 1
  %14 = load i1, ptr %alloca, align 1, !dbg !2082
  ret i1 %14, !dbg !2082
}

define internal i1 @_CNat5RangeIlE7isEmptyHv(ptr addrspace(1) %this.withTI, ptr %0) #21 gc "cangjie" personality ptr @"__cj_personality_v0$" {
allocas:
  %1 = alloca %"record.std.core:Range<Int64>", align 8
  br label %entry

entry:                                            ; preds = %allocas
  %obj.payload = getelementptr ptr, ptr addrspace(1) %this.withTI, i32 1
  call void @llvm.cj.gcread.generic.payload(ptr %1, ptr addrspace(1) %this.withTI, i32 32)
  %2 = call i1 @"_CNat5RangeIlE7isEmptyHv$withoutTI"(ptr %1, ptr %0)
  ret i1 %2
}

; Function Attrs: noinline
define noundef i64 @user.main() #37 gc "cangjie" personality ptr @"__cj_personality_v0$" !dbg !2097 {
allocas:
  %alloca = alloca i64, align 8
  %alloca1 = alloca i64, align 8
  br label %bb0

bb0:                                              ; preds = %allocas
  br label %bb1, !dbg !2098

bb1:                                              ; preds = %bb0
  call anyregcc void @llvm.cj.set.location(), !dbg !2098
  %call = call i64 @"_CN7default6<main>Hv"(), !dbg !2098
  store i64 %call, ptr %alloca1, align 8
  %0 = load i64, ptr %alloca1, align 8, !dbg !2098
  store i64 %0, ptr %alloca, align 8
  %1 = load i64, ptr %alloca, align 8, !dbg !2098
  ret i64 %1, !dbg !2098
}

define void @main(i32 %0, ptr %1) #38 {
entry:
  call void @CJ_MRT_CjRuntimeInit()
  call void @CJ_MRT_SetCommandLineArgs(i32 %0, ptr %1)
  call void @CJ_MRT_CjRuntimeStart(ptr @"cj_entry$")
  ret void
}

define i32 @"cj_entry$"() #39 gc "cangjie" personality ptr @"__cj_personality_v0$" {
allocas:
  %0 = alloca %Unit.Type, align 8
  %1 = alloca %Unit.Type, align 8
  %string.literal = alloca %"record.std.core:String", align 8
  call void @llvm.cj.memset.p0(ptr align 8 %string.literal, i8 0, i64 16, i1 false)
  store %"record.std.core:String" zeroinitializer, ptr %string.literal, align 8
  %2 = alloca %Unit.Type, align 8
  %string.literal4 = alloca %"record.std.core:String", align 8
  call void @llvm.cj.memset.p0(ptr align 8 %string.literal4, i8 0, i64 16, i1 false)
  store %"record.std.core:String" zeroinitializer, ptr %string.literal4, align 8
  %sret = alloca %Unit.Type, align 8
  %3 = alloca %Unit.Type, align 8
  %4 = alloca %Unit.Type, align 8
  %5 = alloca %Unit.Type, align 8
  br label %entry

entry:                                            ; preds = %allocas
  call void @CJ_MCC_CheckThreadLocalDataOffset()
  invoke void @_CGP7defaultiiHv()
          to label %normalDest unwind label %unwindDest

normalDest:                                       ; preds = %entry
  %6 = invoke i64 @user.main()
          to label %normalDest1 unwind label %unwindDest

normalDest1:                                      ; preds = %normalDest
  invoke void @_CNat27CJ_CORE_ExecAtexitCallbacksHv(ptr noalias writable sret(%Unit.Type) %0)
          to label %normalDest2 unwind label %unwindDest

normalDest2:                                      ; preds = %normalDest1
  %7 = icmp slt i64 %6, -2147483648
  %8 = icmp sgt i64 %6, 2147483647
  %9 = or i1 %7, %8
  br i1 %9, label %min.bb, label %check.over

min.bb:                                           ; preds = %normalDest2
  br i1 %7, label %check.over, label %max.bb

max.bb:                                           ; preds = %min.bb
  br label %check.over

check.over:                                       ; preds = %max.bb, %min.bb, %normalDest2
  %result = phi i64 [ %6, %normalDest2 ], [ -2147483648, %min.bb ], [ 2147483647, %max.bb ]
  %trunc = trunc i64 %result to i32
  ret i32 %trunc

unwindDest:                                       ; preds = %normalDest1, %normalDest, %entry
  %landingpad = landingpad token
          catch ptr null
  %exception.wrapper = call ptr @llvm.cj.get.exception.wrapper()
  %post.throw = call ptr addrspace(1) @llvm.cj.post.throw.exception(ptr %exception.wrapper)
  %inst.ti = load ptr, ptr addrspace(1) %post.throw, align 1
  %is.subtype = call i1 @llvm.cj.is.subtype(ptr %inst.ti, ptr @"std.core:OutOfMemoryError.ti")
  br i1 %is.subtype, label %is.OOM, label %judge.Error

is.OOM:                                           ; preds = %unwindDest
  %10 = call ptr addrspace(1) @llvm.cj.gcread.static.ref(ptr @.cjstring.backing)
  %11 = getelementptr inbounds nuw %"record.std.core:String", ptr %string.literal, i32 0, i32 0
  store ptr addrspace(1) %10, ptr %11, align 8
  %12 = load i32, ptr getelementptr inbounds nuw (%"record.std.core:String", ptr @"$const_cjstring.eOeYIhisqu", i32 0, i32 1), align 1
  %13 = getelementptr inbounds nuw %"record.std.core:String", ptr %string.literal, i32 0, i32 1
  store i32 %12, ptr %13, align 8
  %14 = getelementptr inbounds nuw %"record.std.core:String", ptr %string.literal, i32 0, i32 2
  store i32 26, ptr %14, align 4
  invoke void @_CNat8eprintlnHRNat6StringE(ptr noalias writable sret(%Unit.Type) %1, ptr %string.literal)
          to label %normalDest3 unwind label %rethrow

normalDest3:                                      ; preds = %is.OOM
  %15 = call ptr addrspace(1) @llvm.cj.gcread.static.ref(ptr @.cjstring.backing)
  %16 = getelementptr inbounds nuw %"record.std.core:String", ptr %string.literal4, i32 0, i32 0
  store ptr addrspace(1) %15, ptr %16, align 8
  %17 = load i32, ptr getelementptr inbounds nuw (%"record.std.core:String", ptr @"$const_cjstring.5CeEPuGykeB", i32 0, i32 1), align 1
  %18 = getelementptr inbounds nuw %"record.std.core:String", ptr %string.literal4, i32 0, i32 1
  store i32 %17, ptr %18, align 8
  %19 = getelementptr inbounds nuw %"record.std.core:String", ptr %string.literal4, i32 0, i32 2
  store i32 17, ptr %19, align 4
  invoke void @_CNat8eprintlnHRNat6StringE(ptr noalias writable sret(%Unit.Type) %2, ptr %string.literal4)
          to label %normalDest5 unwind label %rethrow

normalDest5:                                      ; preds = %normalDest3
  br label %judge.end

judge.Error:                                      ; preds = %unwindDest
  %inst.ti6 = load ptr, ptr addrspace(1) %post.throw, align 1
  %is.subtype7 = call i1 @llvm.cj.is.subtype(ptr %inst.ti6, ptr @"std.core:Error.ti")
  br i1 %is.subtype7, label %is.Error, label %judge.Exception

is.Error:                                         ; preds = %judge.Error
  %ti = load ptr, ptr addrspace(1) %post.throw, align 8, !invariant.load !6
  %20 = call ptr @llvm.cj.get.vtable.func(ptr %ti, i64 1, i64 2, ptr @"std.core:Error.ti")
  call anyregcc void @llvm.cj.set.location()
  invoke void %20(ptr noalias writable sret(%Unit.Type) %sret, ptr addrspace(1) %post.throw)
          to label %normalDest8 unwind label %rethrow

normalDest8:                                      ; preds = %is.Error
  br label %judge.end

judge.Exception:                                  ; preds = %judge.Error
  %inst.ti9 = load ptr, ptr addrspace(1) %post.throw, align 1
  %is.subtype10 = call i1 @llvm.cj.is.subtype(ptr %inst.ti9, ptr @"std.core:Exception.ti")
  br i1 %is.subtype10, label %is.Exception, label %judge.end

is.Exception:                                     ; preds = %judge.Exception
  invoke void @_CNat15handleExceptionHCNat9ExceptionE(ptr noalias writable sret(%Unit.Type) %3, ptr addrspace(1) %post.throw)
          to label %normalDest11 unwind label %rethrow

normalDest11:                                     ; preds = %is.Exception
  br label %judge.end

judge.end:                                        ; preds = %normalDest11, %judge.Exception, %normalDest8, %normalDest5
  call void @_CNat27CJ_CORE_ExecAtexitCallbacksHv(ptr noalias writable sret(%Unit.Type) %4)
  ret i32 1

rethrow:                                          ; preds = %is.Exception, %is.Error, %normalDest3, %is.OOM
  %landingpad12 = landingpad token
          catch ptr null
  %exception.wrapper13 = call ptr @llvm.cj.get.exception.wrapper()
  %post.throw14 = call ptr addrspace(1) @llvm.cj.post.throw.exception(ptr %exception.wrapper13)
  call void @_CNat27CJ_CORE_ExecAtexitCallbacksHv(ptr noalias writable sret(%Unit.Type) %5)
  ret i32 1
}

declare void @CJ_MCC_CheckThreadLocalDataOffset()

declare void @_CNat27CJ_CORE_ExecAtexitCallbacksHv(ptr noalias writable sret(%Unit.Type)) #21 gc "cangjie"

declare !cj.param.layouts !1170 void @_CNat8eprintlnHRNat6StringE(ptr noalias writable sret(%Unit.Type), ptr readonly captures(none)) #21 gc "cangjie"

; Function Attrs: nounwind willreturn memory(none)
declare ptr @llvm.cj.get.vtable.func(ptr, i64, i64, ptr) #40

declare void @_CNat15handleExceptionHCNat9ExceptionE(ptr noalias writable sret(%Unit.Type), ptr addrspace(1) nonnull align 8 dereferenceable(64)) #21 gc "cangjie"

declare void @CJ_MRT_CjRuntimeInit()

declare void @CJ_MRT_SetCommandLineArgs(i32, ptr)

declare void @CJ_MRT_CjRuntimeStart(ptr)

; Function Attrs: noinline
define ptr @_CGP7defaultir2Hv(ptr %param) #29 gc "cangjie" personality ptr @"__cj_personality_v0$" {
allocas:
  %macro.reset.original.exception = alloca ptr addrspace(1), align 8
  store ptr addrspace(1) null, ptr %macro.reset.original.exception, align 8
  br label %entry

entry:                                            ; preds = %allocas
  invoke void @default.cjstring.materialize.0()
          to label %normalDest unwind label %reset.catch

normalDest:                                       ; preds = %entry
  invoke void @_CGP7defaultifHv()
          to label %normalDest1 unwind label %reset.catch

normalDest1:                                      ; preds = %normalDest
  invoke void @_CGP7defaultilHv()
          to label %normalDest2 unwind label %reset.catch

normalDest2:                                      ; preds = %normalDest1
  invoke void @_CGP7defaultiiHv()
          to label %normalDest3 unwind label %reset.catch

normalDest3:                                      ; preds = %normalDest2
  %0 = getelementptr inbounds nuw %struct.macro.reset.v2, ptr %param, i32 0, i32 0
  %1 = load ptr, ptr %0, align 1
  %2 = getelementptr inbounds nuw %struct.macro.reset.v2, ptr %param, i32 0, i32 1
  %3 = load ptr, ptr %2, align 1
  %4 = call i32 @wrapper.reset.notify.v2(ptr %1, ptr %3, i32 0, ptr null, i64 0, ptr null, i64 0)
  %5 = getelementptr inbounds nuw %struct.macro.reset.v2, ptr %param, i32 0, i32 0
  %6 = getelementptr inbounds nuw %struct.macro.reset.v2, ptr %param, i32 0, i32 1
  %7 = load ptr, ptr %6, align 1
  %8 = icmp eq i32 %4, 0
  %9 = select i1 %8, ptr null, ptr %7
  ret ptr %9

reset.catch:                                      ; preds = %normalDest2, %normalDest1, %normalDest, %entry
  %landingpad = landingpad token
          catch ptr null
  %exception.wrapper = call ptr @llvm.cj.get.exception.wrapper()
  %post.throw = call ptr addrspace(1) @llvm.cj.post.throw.exception(ptr %exception.wrapper)
  store ptr addrspace(1) %post.throw, ptr %macro.reset.original.exception, align 8
  %10 = getelementptr inbounds nuw %struct.macro.reset.v2, ptr %param, i32 0, i32 0
  %11 = load ptr, ptr %10, align 1
  %12 = getelementptr inbounds nuw %struct.macro.reset.v2, ptr %param, i32 0, i32 1
  %13 = load ptr, ptr %12, align 1
  %14 = load ptr addrspace(1), ptr %macro.reset.original.exception, align 8
  %15 = call ptr asm sideeffect "", "=r,0"(ptr addrspace(1) %14) #49
  %16 = invoke ptr @_CN6rt_obj18rtObjGetTypeForAnyHPu(ptr %15)
          to label %normalDest4 unwind label %reset.export.catch

normalDest4:                                      ; preds = %reset.catch
  %17 = invoke ptr @_CN6rt_obj16rtObjGetTypeNameHPu(ptr %16)
          to label %normalDest5 unwind label %reset.export.catch

normalDest5:                                      ; preds = %normalDest4
  %18 = load ptr addrspace(1), ptr %macro.reset.original.exception, align 8
  %19 = invoke i32 @_CNat20reportResetFailureV1HCNat3AnyEPhPuPu(ptr addrspace(1) %18, ptr %17, ptr %13, ptr %11)
          to label %normalDest6 unwind label %reset.export.catch

normalDest6:                                      ; preds = %normalDest5
  %20 = icmp eq i32 %19, 0
  br i1 %20, label %reset.error.reported, label %reset.error.not.reported

reset.error.not.reported:                         ; preds = %normalDest6
  switch i32 %19, label %reset.export.unknown.status [
    i32 -1, label %reset.export.status.1
    i32 -2, label %reset.export.status.2
    i32 -3, label %reset.export.status.3
    i32 -4, label %reset.export.status.4
    i32 -5, label %reset.export.status.5
  ]

reset.export.status.1:                            ; preds = %reset.error.not.reported
  %21 = getelementptr inbounds nuw %struct.macro.reset.v2, ptr %param, i32 0, i32 0
  %22 = load ptr, ptr %21, align 1
  %23 = getelementptr inbounds nuw %struct.macro.reset.v2, ptr %param, i32 0, i32 1
  %24 = load ptr, ptr %23, align 1
  %25 = call i32 @wrapper.reset.notify.v2(ptr %22, ptr %24, i32 4, ptr null, i64 0, ptr @.macro.reset.v2.failure, i64 60)
  %26 = load ptr addrspace(1), ptr %macro.reset.original.exception, align 8
  call void @llvm.cj.throw.exception(ptr addrspace(1) %26) #48
  unreachable

reset.export.status.2:                            ; preds = %reset.error.not.reported
  %27 = getelementptr inbounds nuw %struct.macro.reset.v2, ptr %param, i32 0, i32 0
  %28 = load ptr, ptr %27, align 1
  %29 = getelementptr inbounds nuw %struct.macro.reset.v2, ptr %param, i32 0, i32 1
  %30 = load ptr, ptr %29, align 1
  %31 = call i32 @wrapper.reset.notify.v2(ptr %28, ptr %30, i32 4, ptr null, i64 0, ptr @.macro.reset.v2.failure.1, i64 60)
  %32 = load ptr addrspace(1), ptr %macro.reset.original.exception, align 8
  call void @llvm.cj.throw.exception(ptr addrspace(1) %32) #48
  unreachable

reset.export.status.3:                            ; preds = %reset.error.not.reported
  %33 = getelementptr inbounds nuw %struct.macro.reset.v2, ptr %param, i32 0, i32 0
  %34 = load ptr, ptr %33, align 1
  %35 = getelementptr inbounds nuw %struct.macro.reset.v2, ptr %param, i32 0, i32 1
  %36 = load ptr, ptr %35, align 1
  %37 = call i32 @wrapper.reset.notify.v2(ptr %34, ptr %36, i32 4, ptr null, i64 0, ptr @.macro.reset.v2.failure.2, i64 60)
  %38 = load ptr addrspace(1), ptr %macro.reset.original.exception, align 8
  call void @llvm.cj.throw.exception(ptr addrspace(1) %38) #48
  unreachable

reset.export.status.4:                            ; preds = %reset.error.not.reported
  %39 = getelementptr inbounds nuw %struct.macro.reset.v2, ptr %param, i32 0, i32 0
  %40 = load ptr, ptr %39, align 1
  %41 = getelementptr inbounds nuw %struct.macro.reset.v2, ptr %param, i32 0, i32 1
  %42 = load ptr, ptr %41, align 1
  %43 = call i32 @wrapper.reset.notify.v2(ptr %40, ptr %42, i32 3, ptr null, i64 0, ptr @.macro.reset.v2.failure.3, i64 60)
  %44 = load ptr addrspace(1), ptr %macro.reset.original.exception, align 8
  call void @llvm.cj.throw.exception(ptr addrspace(1) %44) #48
  unreachable

reset.export.status.5:                            ; preds = %reset.error.not.reported
  %45 = getelementptr inbounds nuw %struct.macro.reset.v2, ptr %param, i32 0, i32 0
  %46 = load ptr, ptr %45, align 1
  %47 = getelementptr inbounds nuw %struct.macro.reset.v2, ptr %param, i32 0, i32 1
  %48 = load ptr, ptr %47, align 1
  %49 = call i32 @wrapper.reset.notify.v2(ptr %46, ptr %48, i32 4, ptr null, i64 0, ptr @.macro.reset.v2.failure.4, i64 60)
  %50 = load ptr addrspace(1), ptr %macro.reset.original.exception, align 8
  call void @llvm.cj.throw.exception(ptr addrspace(1) %50) #48
  unreachable

reset.export.unknown.status:                      ; preds = %reset.error.not.reported
  %51 = getelementptr inbounds nuw %struct.macro.reset.v2, ptr %param, i32 0, i32 0
  %52 = load ptr, ptr %51, align 1
  %53 = getelementptr inbounds nuw %struct.macro.reset.v2, ptr %param, i32 0, i32 1
  %54 = load ptr, ptr %53, align 1
  %55 = call i32 @wrapper.reset.notify.v2(ptr %52, ptr %54, i32 4, ptr null, i64 0, ptr @.macro.reset.v2.failure.5, i64 98)
  %56 = load ptr addrspace(1), ptr %macro.reset.original.exception, align 8
  call void @llvm.cj.throw.exception(ptr addrspace(1) %56) #48
  unreachable

reset.error.reported:                             ; preds = %normalDest6
  ret ptr null

reset.export.catch:                               ; preds = %normalDest5, %normalDest4, %reset.catch
  %landingpad7 = landingpad token
          catch ptr null
  %exception.wrapper8 = call ptr @llvm.cj.get.exception.wrapper()
  %post.throw9 = call ptr addrspace(1) @llvm.cj.post.throw.exception(ptr %exception.wrapper8)
  %57 = getelementptr inbounds nuw %struct.macro.reset.v2, ptr %param, i32 0, i32 0
  %58 = load ptr, ptr %57, align 1
  %59 = getelementptr inbounds nuw %struct.macro.reset.v2, ptr %param, i32 0, i32 1
  %60 = load ptr, ptr %59, align 1
  %61 = call i32 @wrapper.reset.notify.v2(ptr %58, ptr %60, i32 4, ptr null, i64 0, ptr @.macro.reset.v2.failure.6, i64 73)
  %62 = load ptr addrspace(1), ptr %macro.reset.original.exception, align 8
  call void @llvm.cj.throw.exception(ptr addrspace(1) %62) #48
  unreachable
}

; Function Attrs: noinline
define void @_CGP7defaultifHv() #29 gc "cangjie" personality ptr @"__cj_personality_v0$" {
entry:
  call void @_CGPatifHv()
  store i1 false, ptr @has_invoked_pkg_init_literal, align 8
  store i1 false, ptr @"$has_applied_pkg_init_func", align 8
  ret void
}

; Function Attrs: noinline
declare void @_CGPatifHv() #41

; Function Attrs: noinline
define private i32 @wrapper.reset.notify.v2(ptr %0, ptr %1, i32 %2, ptr %3, i64 %4, ptr %5, i64 %6) #42 {
entry:
  %7 = call i32 %0(ptr %1, i32 %2, ptr %3, i64 %4, ptr %5, i64 %6)
  ret i32 %7
}

declare noundef i32 @_CNat20reportResetFailureV1HCNat3AnyEPhPuPu(ptr addrspace(1), ptr, ptr, ptr) #21 gc "cangjie"

declare ptr @_CN6rt_obj18rtObjGetTypeForAnyHPu(ptr) #43 gc "cangjie"

declare ptr @_CN6rt_obj16rtObjGetTypeNameHPu(ptr) #43 gc "cangjie"

declare void @_CNat9Exception12getClassNameHv(ptr noalias writable sret(%"record.std.core:String"), ptr addrspace(1) nonnull align 8 dereferenceable(64), ptr) #21 gc "cangjie"

declare void @_CNat9Exception7messagepgHv(ptr noalias writable sret(%"record.std.core:String"), ptr addrspace(1) nonnull align 8 dereferenceable(64), ptr) #21 gc "cangjie"

declare void @_CNat9Exception8toStringHv(ptr noalias writable sret(%"record.std.core:String"), ptr addrspace(1), ptr) #21 gc "cangjie"

declare void @_CNat8ToString8toStringHWlEv(ptr noalias writable sret(%"record.std.core:String"), ptr addrspace(1), ptr) #21 gc "cangjie"

declare i32 @CJ_MCC_PackageInitBegin(ptr, ptr, i32, ptr) #44

; Function Attrs: nounwind
declare void @CJ_MCC_PackageInitComplete(ptr) #45

; Function Attrs: nounwind
declare void @CJ_MCC_PackageInitFail(ptr, i32) #45

; Function Attrs: noreturn nounwind
declare void @CJ_MCC_PackageInitAbort(ptr, ptr, i32, i32) #46

; Function Attrs: nocallback nofree nosync nounwind willreturn memory(argmem: readwrite)
declare void @llvm.memcpy.p1.p0.i64(ptr addrspace(1) noalias writeonly captures(none), ptr noalias readonly captures(none), i64, i1 immarg) #34

; Function Attrs: nounwind willreturn memory(argmem: readwrite)
declare void @llvm.cj.gcwrite.static.ref(ptr addrspace(1), ptr captures(none)) #22

define private ptr @"default:Maybe.Ctor_0.Fn"(i32 %0, ptr %1) unnamed_addr #47 {
entry:
  ret ptr @"default:Maybe:0.ti"
}

define private ptr @"default:Maybe.Ctor_1.Fn"(i32 %0, ptr %1) unnamed_addr #47 {
entry:
  ret ptr @"default:Maybe:1.ti"
}

define private ptr @"default:Payload.Ctor_0.Fn"(i32 %0, ptr %1) unnamed_addr #47 {
entry:
  ret ptr @"default:Payload:0.ti"
}

define private ptr @"default:Payload.Ctor_1.Fn"(i32 %0, ptr %1) unnamed_addr #47 {
entry:
  ret ptr @"default:Payload:1.ti"
}

define private ptr @"default:Payload.Ctor_2.Fn"(i32 %0, ptr %1) unnamed_addr #47 {
entry:
  ret ptr @"default:Payload:2.ti"
}

attributes #0 = { "CFileKlass" "NotModifiableClass" }
attributes #1 = { "CFileKlass" "HasExtPart" }
attributes #2 = { "CFileKlass" }
attributes #3 = { "CJTIOffsets" }
attributes #4 = { "CJTypeName" }
attributes #5 = { "CJTIFields" }
attributes #6 = { "CJGlobalValue" }
attributes #7 = { "cjstring_literal" }
attributes #8 = { "CFileMTable" }
attributes #9 = { "CJFuncTable" }
attributes #10 = { "InnerTypeExtensions" }
attributes #11 = { "CJTITypeArgs" }
attributes #12 = { "CFileTIExt" }
attributes #13 = { "CFileStaticGenericTI" }
attributes #14 = { minsize noinline optsize "cjinit" "frame-pointer"="all" "no-realign-stack" }
attributes #15 = { minsize optsize "frame-pointer"="all" "no-realign-stack" }
attributes #16 = { nounwind memory(inaccessiblemem: readwrite) }
attributes #17 = { minsize noinline optsize "frame-pointer"="all" "no-realign-stack" }
attributes #18 = { nounwind }
attributes #19 = { minsize noinline optsize "cj.string.materialize" "frame-pointer"="all" "no-realign-stack" }
attributes #20 = { "frame-pointer"="all" "no-realign-stack" "record_mut" "thisParamHasBP" }
attributes #21 = { "frame-pointer"="all" "no-realign-stack" }
attributes #22 = { nounwind willreturn memory(argmem: readwrite) }
attributes #23 = { nocallback nocreateundeforpoison nofree nosync nounwind speculatable willreturn memory(none) }
attributes #24 = { nocallback nofree nosync nounwind willreturn memory(none) }
attributes #25 = { cold minsize noinline noreturn optsize "frame-pointer"="all" "no-realign-stack" }
attributes #26 = { nounwind willreturn memory(argmem: read) }
attributes #27 = { noinline "cj.exception.factory" "frame-pointer"="all" "no-realign-stack" }
attributes #28 = { nounwind willreturn memory(argmem: write) }
attributes #29 = { noinline "frame-pointer"="all" "no-realign-stack" }
attributes #30 = { nocallback nofree nosync nounwind willreturn memory(argmem: write) }
attributes #31 = { "cfunc" "cj2c" }
attributes #32 = { nounwind speculatable willreturn memory(none) }
attributes #33 = { nounwind memory(argmem: readwrite) }
attributes #34 = { nocallback nofree nosync nounwind willreturn memory(argmem: readwrite) }
attributes #35 = { "frame-pointer"="all" "hasWithTIWrapper" "no-realign-stack" }
attributes #36 = { "frame-pointer"="all" "hasWithTIWrapper" "no-realign-stack" "record_mut" "thisParamHasBP" }
attributes #37 = { noinline "cjinit" "frame-pointer"="all" "no-realign-stack" }
attributes #38 = { "cjinit" }
attributes #39 = { "cjinit" "frame-pointer"="all" "no-realign-stack" }
attributes #40 = { nounwind willreturn memory(none) }
attributes #41 = { noinline }
attributes #42 = { noinline "cj2c" }
attributes #43 = { "frame-pointer"="all" "gc-leaf-function" "no-realign-stack" }
attributes #44 = { "cj-runtime" }
attributes #45 = { nounwind "cj-runtime" }
attributes #46 = { noreturn nounwind "cj-runtime" }
attributes #47 = { "native-interface-fn" }
attributes #48 = { cold }
attributes #49 = { "gc-leaf-function" }

!llvm.module.flags = !{!93, !94, !95, !96, !97, !98}
!llvm.dbg.cu = !{!99}
!pkg_init_func = !{!133}
!pkg_info = !{!134}
!types = !{!15, !37, !1, !11, !33, !39, !45, !64, !20, !49}
!functions = !{}
!global_variables = !{}

!0 = !{%"record.default:Misaligned" undef}
!1 = !{!"default:Misaligned.ti", !"", !2, !6, !7, !6, !4}
!2 = !{!3, !5}
!3 = !{i32 0, !"a", !4}
!4 = !{!"reflectVersion1", !"none"}
!5 = !{i32 1, !"b", !4}
!6 = !{}
!7 = !{!8}
!8 = !{!"init", !"Unit.ti", !"_CN7default10Misaligned6<init>Hv", !6, !6, !9}
!9 = !{!"public", !"reflectVersion1", !"none"}
!10 = !{%"record.default:Duo" undef}
!11 = !{!"default:Duo.ti", !"", !2, !6, !12, !6, !4}
!12 = !{!13}
!13 = !{!"init", !"Unit.ti", !"_CN7default3Duo6<init>Hv", !6, !6, !9}
!14 = !{%"ObjLayout.default:Node" undef}
!15 = !{!"default:Node.ti", !"", !16, !6, !6, !6, !4}
!16 = !{!17, !18}
!17 = !{i32 0, !"v", !4}
!18 = !{i32 1, !"next", !4}
!19 = !{%"enum.default:Maybe" undef}
!20 = !{!"default:Maybe.ti", !21, !"", !6, !6, !24, !25}
!21 = !{!22, !23}
!22 = !{!"Y", !"default:Maybe.Ctor_0.Fn"}
!23 = !{!"N$_N", !"default:Maybe.Ctor_1.Fn"}
!24 = !{!"", !""}
!25 = !{!"enumKind2", !"reflectVersion1", !"reflectVersion2", !"none"}
!26 = !{%"ObjLayout.default:Maybe:0" undef}
!27 = !{!28}
!28 = !{!"enumCtor", !"none"}
!29 = !{%Bool.Type undef}
!30 = !{%UInt64.Type undef}
!31 = !{%"ObjLayout.default:Maybe:1" undef}
!32 = !{%"record.default:Mixed" undef}
!33 = !{!"default:Mixed.ti", !"", !2, !6, !34, !6, !4}
!34 = !{!35}
!35 = !{!"init", !"Unit.ti", !"_CN7default5Mixed6<init>Hv", !6, !6, !9}
!36 = !{%"ObjLayout.default:MyErr" undef}
!37 = !{!"default:MyErr.ti", !"", !6, !6, !6, !6, !4}
!38 = !{%"record.default:Small" undef}
!39 = !{!"default:Small.ti", !"", !40, !6, !42, !6, !4}
!40 = !{!3, !5, !41}
!41 = !{i32 2, !"c", !4}
!42 = !{!43}
!43 = !{!"init", !"Unit.ti", !"_CN7default5Small6<init>Hv", !6, !6, !9}
!44 = !{%"record.default:Triple" undef}
!45 = !{!"default:Triple.ti", !"", !40, !6, !46, !6, !4}
!46 = !{!47}
!47 = !{!"init", !"Unit.ti", !"_CN7default6Triple6<init>Hv", !6, !6, !9}
!48 = !{%"enum.default:Payload" undef}
!49 = !{!"default:Payload.ti", !50, !"", !6, !6, !54, !55}
!50 = !{!51, !52, !53}
!51 = !{!"A", !"default:Payload.Ctor_0.Fn"}
!52 = !{!"B", !"default:Payload.Ctor_1.Fn"}
!53 = !{!"C", !"default:Payload.Ctor_2.Fn"}
!54 = !{!"", !"", !""}
!55 = !{!"enumKind3", !"reflectVersion1", !"reflectVersion2", !"none"}
!56 = !{%"ObjLayout.default:Payload:0" undef}
!57 = !{%Int32.Type undef}
!58 = !{%UInt8.Type undef}
!59 = !{%Int64.Type undef}
!60 = !{%"ObjLayout.default:Payload:1" undef}
!61 = !{%UInt32.Type undef}
!62 = !{%"ObjLayout.default:Payload:2" undef}
!63 = !{%"record.default:BigAlign" undef}
!64 = !{!"default:BigAlign.ti", !"", !65, !6, !66, !6, !4}
!65 = !{!3}
!66 = !{!67}
!67 = !{!"init", !"Unit.ti", !"_CN7default8BigAlign6<init>Hv", !6, !6, !9}
!68 = !{!"b"}
!69 = !{%"ObjLayout.std.core:Object" undef}
!70 = !{%"ObjLayout.std.core:Exception" undef}
!71 = !{%"record.std.core:Array<T>" undef}
!72 = !{%"ObjLayout.std.core:StringBuilder" undef}
!73 = !{%ArrayLayout.Int64 undef}
!74 = !{%"ObjLayout.std.core:IllegalArgumentException" undef}
!75 = !{%"ObjLayout.std.core:OutOfMemoryError" undef}
!76 = !{%"ObjLayout.std.core:Error" undef}
!77 = !{!"std.core:Object.ti"}
!78 = !{!"default:Node.ti"}
!79 = !{!"std.core:Exception.ti"}
!80 = !{!"default:MyErr.ti"}
!81 = !{%"ObjLayout.std.core:ToString" undef}
!82 = !{!"std.core:ToString.ti"}
!83 = !{%ArrayLayout.UInt8 undef}
!84 = !{%Float64.Type undef}
!85 = !{%"record.std.core:String" undef}
!86 = !{%ArrayLayout.UInt64 undef}
!87 = !{%enum.OptionLike.Ref undef}
!88 = !{%VArray.0a undef}
!89 = !{%Int8.Type undef}
!90 = !{%ArrayLayout.refArray undef}
!91 = !{%"ObjLayout.std.core:StackTraceElement" undef}
!92 = !{%Unit.Type undef}
!93 = !{i32 2, !"CJBC", i32 1}
!94 = !{i32 2, !"Cangjie_OPT", i32 0}
!95 = !{i32 2, !"CJ.CangjieRuntimeABI", i32 1}
!96 = !{i32 2, !"CJ.NativeRuntimeABI", i32 1}
!97 = !{i32 2, !"Debug Info Version", i32 3}
!98 = !{i32 2, !"Dwarf Version", i32 4}
!99 = distinct !DICompileUnit(language: DW_LANG_C_plus_plus_14, file: !100, producer: "Cangjie Compiler", isOptimized: false, runtimeVersion: 0, emissionKind: FullDebug, enums: !101, splitDebugInlining: false)
!100 = !DIFile(filename: "0-default", directory: ".")
!101 = !{!102, !109, !116, !117, !118, !119, !120, !121, !122, !123, !129}
!102 = !DICompositeType(tag: DW_TAG_enumeration_type, name: "Option<default::Node>", scope: !104, file: !103, line: 20, baseType: !105, size: 8, flags: DIFlagEnumClass, elements: !106, identifier: "Enum-_CNat6OptionIG_E<Class-_CN7default4NodeE&>")
!103 = !DIFile(filename: "option.cj", directory: "std.core")
!104 = !DINamespace(name: "default", scope: null)
!105 = !DIBasicType(name: "Int32", size: 8, encoding: DW_ATE_signed)
!106 = !{!107, !108}
!107 = !DIEnumerator(name: "Some", value: 0)
!108 = !DIEnumerator(name: "N$_None", value: 1)
!109 = !DICompositeType(tag: DW_TAG_enumeration_type, name: "Ordering", scope: !104, file: !110, line: 209, baseType: !111, size: 32, flags: DIFlagEnumClass, elements: !112, identifier: "Enum-_CNat8OrderingE")
!110 = !DIFile(filename: "comparable.cj", directory: "std.core")
!111 = !DIBasicType(name: "Int32", size: 32, encoding: DW_ATE_signed)
!112 = !{!113, !114, !115}
!113 = !DIEnumerator(name: "LT", value: 0)
!114 = !DIEnumerator(name: "GT", value: 1)
!115 = !DIEnumerator(name: "EQ", value: 2)
!116 = !DICompositeType(tag: DW_TAG_enumeration_type, name: "Ordering", scope: !104, file: !110, line: 209, baseType: !111, size: 32, flags: DIFlagEnumClass, elements: !112, identifier: "Enum-_CNat8OrderingE @local!")
!117 = !DICompositeType(tag: DW_TAG_enumeration_type, name: "Ordering", scope: !104, file: !110, line: 209, baseType: !111, size: 32, flags: DIFlagEnumClass, elements: !112, identifier: "Enum-_CNat8OrderingE @local?")
!118 = !DICompositeType(tag: DW_TAG_enumeration_type, name: "Option<$G_T>", scope: !104, file: !103, line: 20, baseType: !105, size: 8, flags: DIFlagEnumClass, elements: !106, identifier: "Enum-_CNat6OptionIG_E<Generic-_CNatXNNat6OptionIG_EUoption$K_1TE>")
!119 = !DICompositeType(tag: DW_TAG_enumeration_type, name: "Option<$G_T>", scope: !104, file: !103, line: 20, baseType: !105, size: 8, flags: DIFlagEnumClass, elements: !106, identifier: "Enum-_CNat6OptionIG_E<Generic-_CNat6OptionIG_E1TE>")
!120 = !DICompositeType(tag: DW_TAG_enumeration_type, name: "Option<$G_T>", scope: !104, file: !103, line: 20, baseType: !105, size: 8, flags: DIFlagEnumClass, elements: !106, identifier: "Enum-_CNat6OptionIG_E<Generic-_CNatXNNat6OptionIG_EUoption$K_1TE> @local!")
!121 = !DICompositeType(tag: DW_TAG_enumeration_type, name: "Option<$G_T>", scope: !104, file: !103, line: 20, baseType: !105, size: 8, flags: DIFlagEnumClass, elements: !106, identifier: "Enum-_CNat6OptionIG_E<Generic-_CNatXNNat6OptionIG_EUoption$K_1TE> @local?")
!122 = !DICompositeType(tag: DW_TAG_enumeration_type, name: "Option<std.core::Exception>", scope: !104, file: !103, line: 20, baseType: !105, size: 8, flags: DIFlagEnumClass, elements: !106, identifier: "Enum-_CNat6OptionIG_E<Class-_CNat9ExceptionE&>")
!123 = !DICompositeType(tag: DW_TAG_enumeration_type, name: "Payload", scope: !104, file: !124, line: 22, baseType: !111, size: 32, flags: DIFlagEnumClass, elements: !125, identifier: "Enum-_CN7default7PayloadE")
!124 = !DIFile(filename: "abi.cj", directory: "/tmp/wave24_codex_formal/codegen_abi_rtti_dwarf/probe")
!125 = !{!126, !127, !128}
!126 = !DIEnumerator(name: "A", value: 0)
!127 = !DIEnumerator(name: "B", value: 1)
!128 = !DIEnumerator(name: "C", value: 2)
!129 = !DICompositeType(tag: DW_TAG_enumeration_type, name: "Maybe", scope: !104, file: !124, line: 23, baseType: !105, size: 8, flags: DIFlagEnumClass, elements: !130, identifier: "Enum-_CN7default5MaybeE")
!130 = !{!131, !132}
!131 = !DIEnumerator(name: "Y", value: 0)
!132 = !DIEnumerator(name: "N$_N", value: 1)
!133 = !{!"_CGP7defaultiiHv"}
!134 = !{i32 1, !"", !"default", !"default", !"default_default", !""}
!135 = distinct !DISubprogram(name: "_CGP7defaultfiHv", linkageName: "_CGP7defaultfiHv", scope: !104, file: !136, type: !137, flags: DIFlagArtificial | DIFlagPrototyped, spFlags: DISPFlagDefinition, unit: !99)
!136 = !DIFile(filename: "", directory: "")
!137 = !DISubroutineType(types: !138)
!138 = !{!139}
!139 = !DICompositeType(tag: DW_TAG_structure_type, name: "Unit", file: !100, size: 8, align: 1, elements: !6, identifier: "Unit.Type")
!140 = !DILocation(line: 0, scope: !135, isImplicitCode: true)
!141 = distinct !DISubprogram(name: "_CGP7defaultflHv", linkageName: "_CGP7defaultflHv", scope: !104, file: !136, type: !137, flags: DIFlagArtificial | DIFlagPrototyped, spFlags: DISPFlagDefinition, unit: !99)
!142 = !DILocation(line: 0, scope: !141, isImplicitCode: true)
!143 = distinct !DISubprogram(name: "_CGP7defaultiiHv", linkageName: "_CGP7defaultiiHv", scope: !104, file: !136, type: !137, flags: DIFlagArtificial | DIFlagPrototyped, spFlags: DISPFlagDefinition, unit: !99)
!144 = !DILocation(line: 0, scope: !143)
!145 = !DILocation(line: 0, scope: !143, isImplicitCode: true)
!146 = distinct !DISubprogram(name: "_CGP7defaultilHv", linkageName: "_CGP7defaultilHv", scope: !104, file: !136, type: !137, flags: DIFlagArtificial | DIFlagPrototyped, spFlags: DISPFlagDefinition, unit: !99)
!147 = !DILocation(line: 0, scope: !146)
!148 = !DILocation(line: 0, scope: !146, isImplicitCode: true)
!149 = distinct !DISubprogram(name: "init", linkageName: "_CN7default10Misaligned6<init>Hv", scope: !150, file: !124, line: 10, type: !158, scopeLine: 10, flags: DIFlagPrototyped, spFlags: DISPFlagDefinition, unit: !99, declaration: !159, retainedNodes: !160)
!150 = distinct !DICompositeType(tag: DW_TAG_structure_type, name: "Misaligned", scope: !104, file: !124, line: 10, size: 72, align: 1, elements: !151, identifier: "$0_Struct-_CN7default10MisalignedE")
!151 = !{!152, !155}
!152 = !DIDerivedType(tag: DW_TAG_member, name: "a", scope: !150, file: !124, line: 1, baseType: !153, size: 8, align: 1)
!153 = !DIDerivedType(tag: DW_TAG_typedef, name: "UInt8", file: !100, baseType: !154)
!154 = !DIBasicType(name: "UInt8", size: 8, encoding: DW_ATE_unsigned)
!155 = !DIDerivedType(tag: DW_TAG_member, name: "b", scope: !150, file: !124, line: 1, baseType: !156, size: 64, align: 1, offset: 8)
!156 = !DIDerivedType(tag: DW_TAG_typedef, name: "UInt64", file: !100, baseType: !157)
!157 = !DIBasicType(name: "UInt64", size: 64, encoding: DW_ATE_unsigned)
!158 = !DISubroutineType(types: !6)
!159 = !DISubprogram(name: "init", linkageName: "_CN7default10Misaligned6<init>Hv", scope: !150, file: !124, line: 10, type: !158, scopeLine: 10, flags: DIFlagPrototyped, spFlags: 0)
!160 = !{!161}
!161 = !DILocalVariable(name: "this", arg: 1, scope: !149, file: !136, type: !162, flags: DIFlagArtificial | DIFlagObjectPointer)
!162 = !DIDerivedType(tag: DW_TAG_const_type, baseType: !150)
!163 = !DILocation(line: 0, scope: !149, isImplicitCode: true)
!164 = !DILocation(line: 0, scope: !149)
!165 = !DILocation(line: 10, column: 21, scope: !149)
!166 = !DILocation(line: 10, column: 39, scope: !149)
!167 = !DILocation(line: 10, column: 18, scope: !149)
!168 = distinct !DISubprogram(name: "init", linkageName: "_CN7default3Duo6<init>Hv", scope: !169, file: !124, line: 12, type: !158, scopeLine: 12, flags: DIFlagPrototyped, spFlags: DISPFlagDefinition, unit: !99, declaration: !175, retainedNodes: !176)
!169 = distinct !DICompositeType(tag: DW_TAG_structure_type, name: "Duo", scope: !104, file: !124, line: 12, size: 128, align: 8, elements: !170, identifier: "$0_Struct-_CN7default3DuoE")
!170 = !{!171, !174}
!171 = !DIDerivedType(tag: DW_TAG_member, name: "a", scope: !169, file: !124, line: 1, baseType: !172, size: 64, align: 8)
!172 = !DIDerivedType(tag: DW_TAG_typedef, name: "Int64", file: !100, baseType: !173)
!173 = !DIBasicType(name: "Int64", size: 64, encoding: DW_ATE_signed)
!174 = !DIDerivedType(tag: DW_TAG_member, name: "b", scope: !169, file: !124, line: 1, baseType: !172, size: 64, align: 8, offset: 64)
!175 = !DISubprogram(name: "init", linkageName: "_CN7default3Duo6<init>Hv", scope: !169, file: !124, line: 12, type: !158, scopeLine: 12, flags: DIFlagPrototyped, spFlags: 0)
!176 = !{!177}
!177 = !DILocalVariable(name: "this", arg: 1, scope: !168, file: !136, type: !178, flags: DIFlagArtificial | DIFlagObjectPointer)
!178 = !DIDerivedType(tag: DW_TAG_const_type, baseType: !169)
!179 = !DILocation(line: 0, scope: !168, isImplicitCode: true)
!180 = !DILocation(line: 0, scope: !168)
!181 = !DILocation(line: 12, column: 14, scope: !168)
!182 = !DILocation(line: 12, column: 32, scope: !168)
!183 = !DILocation(line: 12, column: 11, scope: !168)
!184 = distinct !DISubprogram(name: "init", linkageName: "_CN7default4Node6<init>HlNNat6OptionICNY_Y0_EE", scope: !185, file: !124, line: 44, type: !1058, scopeLine: 44, flags: DIFlagPrototyped, spFlags: DISPFlagDefinition, unit: !99, declaration: !1054, retainedNodes: !1060)
!185 = distinct !DICompositeType(tag: DW_TAG_class_type, name: "Node", scope: !104, file: !124, line: 41, size: 192, flags: DIFlagTypePassByReference, elements: !186, identifier: "Class-_CN7default4NodeE")
!186 = !{!187, !189, !190, !1054}
!187 = !DIDerivedType(tag: DW_TAG_inheritance, scope: !185, baseType: !188, extraData: i32 0)
!188 = distinct !DICompositeType(tag: DW_TAG_class_type, name: "Object", file: !100, size: 64, flags: DIFlagTypePassByReference, identifier: "Object")
!189 = !DIDerivedType(tag: DW_TAG_member, name: "v", scope: !185, file: !124, line: 42, baseType: !172, size: 64, align: 8, offset: 64)
!190 = !DIDerivedType(tag: DW_TAG_member, name: "next", scope: !185, file: !124, line: 43, baseType: !191, size: 64, align: 8, offset: 128)
!191 = !DIDerivedType(tag: DW_TAG_pointer_type, baseType: !192, size: 64, dwarfAddressSpace: 0)
!192 = distinct !DICompositeType(tag: DW_TAG_structure_type, name: "E2$Option<default::Node>", scope: !193, file: !103, line: 20, size: 192, elements: !194, identifier: "$0_Enum-_CNat6OptionIG_E<Class-_CN7default4NodeE&>")
!193 = !DINamespace(name: "std.core", scope: null)
!194 = !{!195, !196, !197, !1052, !1053}
!195 = !DIDerivedType(tag: DW_TAG_member, name: "constructor_R", scope: !192, file: !103, baseType: !102, size: 8, offset: 64)
!196 = !DIDerivedType(tag: DW_TAG_member, name: "val", scope: !192, file: !103, baseType: !185, size: 192)
!197 = !DIDerivedType(tag: DW_TAG_inheritance, scope: !192, baseType: !198, extraData: i32 0)
!198 = !DIDerivedType(tag: DW_TAG_typedef, name: "Equatable<std.core::Option<$G_T>>", file: !199, baseType: !200)
!199 = !DIFile(filename: "equatable.cj", directory: "std.core")
!200 = distinct !DICompositeType(tag: DW_TAG_class_type, name: "Interface$Equatable<std.core::Option<$G_T>>", scope: !193, file: !199, line: 39, size: 64, flags: DIFlagTypePassByReference, elements: !201, identifier: "Class-_CNat9EquatableIG_E<Enum-_CNat6OptionIG_E<Generic-_CNatXNNat6OptionIG_EUoption$K_1TE>>")
!201 = !{!202, !1026, !1041, !1045, !1048, !1051}
!202 = !DIDerivedType(tag: DW_TAG_inheritance, scope: !200, baseType: !203, extraData: i32 0)
!203 = !DIDerivedType(tag: DW_TAG_typedef, name: "Equal<std.core::Option<$G_T>>", file: !199, baseType: !204)
!204 = distinct !DICompositeType(tag: DW_TAG_class_type, name: "Interface$Equal<std.core::Option<$G_T>>", scope: !193, file: !199, line: 11, size: 64, flags: DIFlagTypePassByReference, elements: !205, identifier: "Class-_CNat5EqualIG_E<Enum-_CNat6OptionIG_E<Generic-_CNatXNNat6OptionIG_EUoption$K_1TE>>")
!205 = !{!206, !1005, !1015, !1025}
!206 = !DISubprogram(name: "==", linkageName: "_CNat5EqualIG_EeqHG_", scope: !204, file: !199, type: !207, virtualIndex: 0, flags: DIFlagPrototyped, spFlags: DISPFlagPureVirtual)
!207 = !DISubroutineType(types: !208)
!208 = !{!209, !211, !212}
!209 = !DIDerivedType(tag: DW_TAG_typedef, name: "Bool", file: !100, baseType: !210)
!210 = !DIBasicType(name: "Bool", size: 8, encoding: DW_ATE_boolean)
!211 = !DIDerivedType(tag: DW_TAG_ptr_to_member_type, baseType: !204, align: 64, flags: DIFlagArtificial | DIFlagObjectPointer, extraData: !204)
!212 = distinct !DICompositeType(tag: DW_TAG_structure_type, name: "E2$Option<$G_T>", scope: !193, file: !103, line: 20, size: 96, elements: !213, identifier: "Enum-_CNat6OptionIG_E<Generic-_CNatXNNat6OptionIG_EUoption$K_1TE>")
!213 = !{!214, !215, !993, !994, !995}
!214 = !DIDerivedType(tag: DW_TAG_inheritance, scope: !212, baseType: !200, extraData: i32 0)
!215 = !DIDerivedType(tag: DW_TAG_inheritance, scope: !212, baseType: !216, extraData: i32 0)
!216 = !DIDerivedType(tag: DW_TAG_typedef, name: "ToString", file: !217, baseType: !218)
!217 = !DIFile(filename: "to_string.cj", directory: "std.core")
!218 = distinct !DICompositeType(tag: DW_TAG_class_type, name: "Interface$ToString", scope: !193, file: !217, line: 17, size: 64, flags: DIFlagTypePassByReference, elements: !219, identifier: "Class-_CNat8ToStringE")
!219 = !{!220, !990}
!220 = !DISubprogram(name: "toString", linkageName: "_CNat8ToString8toStringHv", scope: !218, file: !217, type: !221, virtualIndex: 0, flags: DIFlagPrototyped, spFlags: DISPFlagPureVirtual)
!221 = !DISubroutineType(types: !222)
!222 = !{!223, !989}
!223 = distinct !DICompositeType(tag: DW_TAG_structure_type, name: "String", scope: !193, file: !224, line: 32, size: 128, align: 8, elements: !225, identifier: "$0_Struct-_CNat6StringE")
!224 = !DIFile(filename: "string.cj", directory: "std.core")
!225 = !{!226, !732, !981, !982, !983, !984, !988}
!226 = !DIDerivedType(tag: DW_TAG_inheritance, scope: !223, baseType: !227, extraData: i32 0)
!227 = !DIDerivedType(tag: DW_TAG_typedef, name: "Collection<UInt8>", file: !228, baseType: !229)
!228 = !DIFile(filename: "collection.cj", directory: "std.core")
!229 = distinct !DICompositeType(tag: DW_TAG_class_type, name: "Interface$Collection<UInt8>", scope: !193, file: !228, line: 18, size: 64, flags: DIFlagTypePassByReference, elements: !230, identifier: "Class-_CNat10CollectionIG_E<UInt8>")
!230 = !{!231, !258, !262, !265, !695, !696, !714}
!231 = !DIDerivedType(tag: DW_TAG_inheritance, scope: !229, baseType: !232, extraData: i32 0)
!232 = !DIDerivedType(tag: DW_TAG_typedef, name: "Iterable<UInt8>", file: !233, baseType: !234)
!233 = !DIFile(filename: "iterator.cj", directory: "std.core")
!234 = distinct !DICompositeType(tag: DW_TAG_class_type, name: "Interface$Iterable<UInt8>", scope: !193, file: !233, line: 14, size: 64, flags: DIFlagTypePassByReference, elements: !235, identifier: "Class-_CNat8IterableIG_E<UInt8>")
!235 = !{!236, !244, !251}
!236 = !DISubprogram(name: "iterator", linkageName: "_CNat8IterableIG_E8iteratorHv", scope: !234, file: !233, type: !237, virtualIndex: 0, flags: DIFlagPrototyped, spFlags: DISPFlagPureVirtual)
!237 = !DISubroutineType(types: !238)
!238 = !{!239, !243}
!239 = distinct !DICompositeType(tag: DW_TAG_class_type, name: "Iterator<UInt8>", scope: !193, file: !233, line: 31, size: 64, flags: DIFlagTypePassByReference, elements: !240, identifier: "Class-_CNat8IteratorIG_E<UInt8>")
!240 = !{!241, !242}
!241 = !DIDerivedType(tag: DW_TAG_inheritance, scope: !239, baseType: !188, extraData: i32 0)
!242 = !DIDerivedType(tag: DW_TAG_inheritance, scope: !239, baseType: !234, extraData: i32 0)
!243 = !DIDerivedType(tag: DW_TAG_ptr_to_member_type, baseType: !234, align: 64, flags: DIFlagArtificial | DIFlagObjectPointer, extraData: !234)
!244 = !DISubprogram(name: "iterator", linkageName: "_CNat8IterableIG_E8iteratorHWLEv", scope: !234, file: !233, type: !245, flags: DIFlagPrototyped, spFlags: 0)
!245 = !DISubroutineType(types: !246)
!246 = !{!247, !243}
!247 = distinct !DICompositeType(tag: DW_TAG_class_type, name: "Iterator<UInt8>", scope: !193, file: !233, line: 31, size: 64, flags: DIFlagTypePassByReference, elements: !248, identifier: "Class-_CNat8IteratorIG_E<UInt8> @local!")
!248 = !{!249, !250}
!249 = !DIDerivedType(tag: DW_TAG_inheritance, scope: !247, baseType: !188, extraData: i32 0)
!250 = !DIDerivedType(tag: DW_TAG_inheritance, scope: !247, baseType: !234, extraData: i32 0)
!251 = !DISubprogram(name: "iterator", linkageName: "_CNat8IterableIG_E8iteratorHWlEv", scope: !234, file: !233, type: !252, flags: DIFlagPrototyped, spFlags: 0)
!252 = !DISubroutineType(types: !253)
!253 = !{!254, !243}
!254 = distinct !DICompositeType(tag: DW_TAG_class_type, name: "Iterator<UInt8>", scope: !193, file: !233, line: 31, size: 64, flags: DIFlagTypePassByReference, elements: !255, identifier: "Class-_CNat8IteratorIG_E<UInt8> @local?")
!255 = !{!256, !257}
!256 = !DIDerivedType(tag: DW_TAG_inheritance, scope: !254, baseType: !188, extraData: i32 0)
!257 = !DIDerivedType(tag: DW_TAG_inheritance, scope: !254, baseType: !234, extraData: i32 0)
!258 = !DISubprogram(name: "$sizeget", linkageName: "_CNat10CollectionIG_E4sizepgHv", scope: !229, file: !228, type: !259, virtualIndex: 0, flags: DIFlagPrototyped, spFlags: DISPFlagPureVirtual)
!259 = !DISubroutineType(types: !260)
!260 = !{!172, !261}
!261 = !DIDerivedType(tag: DW_TAG_ptr_to_member_type, baseType: !229, align: 64, flags: DIFlagArtificial | DIFlagObjectPointer, extraData: !229)
!262 = !DISubprogram(name: "isEmpty", linkageName: "_CNat10CollectionIG_E7isEmptyHv", scope: !229, file: !228, type: !263, virtualIndex: 0, flags: DIFlagPrototyped, spFlags: DISPFlagPureVirtual)
!263 = !DISubroutineType(types: !264)
!264 = !{!209, !261}
!265 = !DISubprogram(name: "toArray", linkageName: "_CNat10CollectionIG_E7toArrayHv", scope: !229, file: !228, type: !266, flags: DIFlagPrototyped, spFlags: 0)
!266 = !DISubroutineType(types: !267)
!267 = !{!268, !261}
!268 = distinct !DICompositeType(tag: DW_TAG_structure_type, name: "Array<UInt8>", scope: !193, file: !269, line: 81, size: 192, align: 8, elements: !270, identifier: "$0_Struct-_CNat5ArrayIG_E<UInt8>")
!269 = !DIFile(filename: "array.cj", directory: "std.core")
!270 = !{!271, !682, !683, !684, !693, !694}
!271 = !DIDerivedType(tag: DW_TAG_inheritance, scope: !268, baseType: !272, extraData: i32 0)
!272 = !DIDerivedType(tag: DW_TAG_typedef, name: "Collection<$G_T>", file: !228, baseType: !273)
!273 = distinct !DICompositeType(tag: DW_TAG_class_type, name: "Interface$Collection<$G_T>", scope: !193, file: !228, line: 18, size: 64, flags: DIFlagTypePassByReference, elements: !274, identifier: "Class-_CNat10CollectionIG_E<Generic-_CNatXRNat5ArrayIG_EUarray_common$K_1TE>")
!274 = !{!275, !332, !336, !339, !557, !558, !574, !590}
!275 = !DIDerivedType(tag: DW_TAG_inheritance, scope: !273, baseType: !276, extraData: i32 0)
!276 = !DIDerivedType(tag: DW_TAG_typedef, name: "Iterable<$G_T>", file: !233, baseType: !277)
!277 = distinct !DICompositeType(tag: DW_TAG_class_type, name: "Interface$Iterable<$G_T>", scope: !193, file: !233, line: 14, size: 64, flags: DIFlagTypePassByReference, elements: !278, identifier: "Class-_CNat8IterableIG_E<Generic-_CNatXRNat5ArrayIG_EUarray_common$K_1TE>")
!278 = !{!279, !287, !294, !301}
!279 = !DISubprogram(name: "iterator", linkageName: "_CNat8IterableIG_E8iteratorHv", scope: !277, file: !233, type: !280, virtualIndex: 0, flags: DIFlagPrototyped, spFlags: DISPFlagPureVirtual)
!280 = !DISubroutineType(types: !281)
!281 = !{!282, !286}
!282 = distinct !DICompositeType(tag: DW_TAG_class_type, name: "Iterator<$G_T>", scope: !193, file: !233, line: 31, size: 64, flags: DIFlagTypePassByReference, elements: !283, identifier: "Class-_CNat8IteratorIG_E<Generic-_CNatXRNat5ArrayIG_EUarray_common$K_1TE>")
!283 = !{!284, !285}
!284 = !DIDerivedType(tag: DW_TAG_inheritance, scope: !282, baseType: !188, extraData: i32 0)
!285 = !DIDerivedType(tag: DW_TAG_inheritance, scope: !282, baseType: !277, extraData: i32 0)
!286 = !DIDerivedType(tag: DW_TAG_ptr_to_member_type, baseType: !277, align: 64, flags: DIFlagArtificial | DIFlagObjectPointer, extraData: !277)
!287 = !DISubprogram(name: "iterator", linkageName: "_CNat8IterableIG_E8iteratorHWLEv", scope: !277, file: !233, type: !288, flags: DIFlagPrototyped, spFlags: 0)
!288 = !DISubroutineType(types: !289)
!289 = !{!290, !286}
!290 = distinct !DICompositeType(tag: DW_TAG_class_type, name: "Iterator<$G_T>", scope: !193, file: !233, line: 31, size: 64, flags: DIFlagTypePassByReference, elements: !291, identifier: "Class-_CNat8IteratorIG_E<Generic-_CNatXRNat5ArrayIG_EUarray_common$K_1TE> @local!")
!291 = !{!292, !293}
!292 = !DIDerivedType(tag: DW_TAG_inheritance, scope: !290, baseType: !188, extraData: i32 0)
!293 = !DIDerivedType(tag: DW_TAG_inheritance, scope: !290, baseType: !277, extraData: i32 0)
!294 = !DISubprogram(name: "iterator", linkageName: "_CNat8IterableIG_E8iteratorHWlEv", scope: !277, file: !233, type: !295, flags: DIFlagPrototyped, spFlags: 0)
!295 = !DISubroutineType(types: !296)
!296 = !{!297, !286}
!297 = distinct !DICompositeType(tag: DW_TAG_class_type, name: "Iterator<$G_T>", scope: !193, file: !233, line: 31, size: 64, flags: DIFlagTypePassByReference, elements: !298, identifier: "Class-_CNat8IteratorIG_E<Generic-_CNatXRNat5ArrayIG_EUarray_common$K_1TE> @local?")
!298 = !{!299, !300}
!299 = !DIDerivedType(tag: DW_TAG_inheritance, scope: !297, baseType: !188, extraData: i32 0)
!300 = !DIDerivedType(tag: DW_TAG_inheritance, scope: !297, baseType: !277, extraData: i32 0)
!301 = !DISubprogram(name: "$GetGenericDef", linkageName: "$GetGenericDef", scope: !277, file: !100, type: !302, flags: DIFlagPrototyped, spFlags: 0)
!302 = !DISubroutineType(types: !303)
!303 = !{!304}
!304 = !DIDerivedType(tag: DW_TAG_typedef, name: "Iterable<$G_E>", file: !233, baseType: !305)
!305 = distinct !DICompositeType(tag: DW_TAG_class_type, name: "Interface$Iterable<$G_E>", scope: !193, file: !233, line: 14, size: 64, flags: DIFlagTypePassByReference, elements: !306, identifier: "Class-_CNat8IterableIG_E<Generic-_CNat8IterableIG_E1EE>")
!306 = !{!307, !315, !322, !329}
!307 = !DISubprogram(name: "iterator", linkageName: "_CNat8IterableIG_E8iteratorHv", scope: !305, file: !233, type: !308, virtualIndex: 0, flags: DIFlagPrototyped, spFlags: DISPFlagPureVirtual)
!308 = !DISubroutineType(types: !309)
!309 = !{!310, !314}
!310 = distinct !DICompositeType(tag: DW_TAG_class_type, name: "Iterator<$G_E>", scope: !193, file: !233, line: 31, size: 64, flags: DIFlagTypePassByReference, elements: !311, identifier: "Class-_CNat8IteratorIG_E<Generic-_CNat8IterableIG_E1EE>")
!311 = !{!312, !313}
!312 = !DIDerivedType(tag: DW_TAG_inheritance, scope: !310, baseType: !188, extraData: i32 0)
!313 = !DIDerivedType(tag: DW_TAG_inheritance, scope: !310, baseType: !305, extraData: i32 0)
!314 = !DIDerivedType(tag: DW_TAG_ptr_to_member_type, baseType: !305, align: 64, flags: DIFlagArtificial | DIFlagObjectPointer, extraData: !305)
!315 = !DISubprogram(name: "iterator", linkageName: "_CNat8IterableIG_E8iteratorHWLEv", scope: !305, file: !233, type: !316, flags: DIFlagPrototyped, spFlags: 0)
!316 = !DISubroutineType(types: !317)
!317 = !{!318, !314}
!318 = distinct !DICompositeType(tag: DW_TAG_class_type, name: "Iterator<$G_E>", scope: !193, file: !233, line: 31, size: 64, flags: DIFlagTypePassByReference, elements: !319, identifier: "Class-_CNat8IteratorIG_E<Generic-_CNat8IterableIG_E1EE> @local!")
!319 = !{!320, !321}
!320 = !DIDerivedType(tag: DW_TAG_inheritance, scope: !318, baseType: !188, extraData: i32 0)
!321 = !DIDerivedType(tag: DW_TAG_inheritance, scope: !318, baseType: !305, extraData: i32 0)
!322 = !DISubprogram(name: "iterator", linkageName: "_CNat8IterableIG_E8iteratorHWlEv", scope: !305, file: !233, type: !323, flags: DIFlagPrototyped, spFlags: 0)
!323 = !DISubroutineType(types: !324)
!324 = !{!325, !314}
!325 = distinct !DICompositeType(tag: DW_TAG_class_type, name: "Iterator<$G_E>", scope: !193, file: !233, line: 31, size: 64, flags: DIFlagTypePassByReference, elements: !326, identifier: "Class-_CNat8IteratorIG_E<Generic-_CNat8IterableIG_E1EE> @local?")
!326 = !{!327, !328}
!327 = !DIDerivedType(tag: DW_TAG_inheritance, scope: !325, baseType: !188, extraData: i32 0)
!328 = !DIDerivedType(tag: DW_TAG_inheritance, scope: !325, baseType: !305, extraData: i32 0)
!329 = !DISubprogram(name: "$GetGenericDef", linkageName: "$GetGenericDef", scope: !305, file: !100, type: !330, flags: DIFlagPrototyped, spFlags: 0)
!330 = !DISubroutineType(types: !331)
!331 = !{!305}
!332 = !DISubprogram(name: "$sizeget", linkageName: "_CNat10CollectionIG_E4sizepgHv", scope: !273, file: !228, type: !333, virtualIndex: 0, flags: DIFlagPrototyped, spFlags: DISPFlagPureVirtual)
!333 = !DISubroutineType(types: !334)
!334 = !{!172, !335}
!335 = !DIDerivedType(tag: DW_TAG_ptr_to_member_type, baseType: !273, align: 64, flags: DIFlagArtificial | DIFlagObjectPointer, extraData: !273)
!336 = !DISubprogram(name: "isEmpty", linkageName: "_CNat10CollectionIG_E7isEmptyHv", scope: !273, file: !228, type: !337, virtualIndex: 0, flags: DIFlagPrototyped, spFlags: DISPFlagPureVirtual)
!337 = !DISubroutineType(types: !338)
!338 = !{!209, !335}
!339 = !DISubprogram(name: "toArray", linkageName: "_CNat10CollectionIG_E7toArrayHv", scope: !273, file: !228, type: !340, flags: DIFlagPrototyped, spFlags: 0)
!340 = !DISubroutineType(types: !341)
!341 = !{!342, !335}
!342 = distinct !DICompositeType(tag: DW_TAG_structure_type, name: "Array<$G_T>", scope: !193, file: !269, line: 81, size: 192, align: 8, elements: !343, identifier: "$0_Struct-_CNat5ArrayIG_E<Generic-_CNatXRNat5ArrayIG_EUarray_common$K_1TE>")
!343 = !{!344, !345, !346, !549, !555, !556}
!344 = !DIDerivedType(tag: DW_TAG_inheritance, scope: !342, baseType: !273, extraData: i32 0)
!345 = !DIDerivedType(tag: DW_TAG_inheritance, scope: !342, baseType: !218, extraData: i32 0)
!346 = !DIDerivedType(tag: DW_TAG_inheritance, scope: !342, baseType: !347, extraData: i32 0)
!347 = !DIDerivedType(tag: DW_TAG_typedef, name: "Equatable<std.core::Array<$G_T>>", file: !199, baseType: !348)
!348 = distinct !DICompositeType(tag: DW_TAG_class_type, name: "Interface$Equatable<std.core::Array<$G_T>>", scope: !193, file: !199, line: 39, size: 64, flags: DIFlagTypePassByReference, elements: !349, identifier: "Class-_CNat9EquatableIG_E<Struct-_CNat5ArrayIG_E<Generic-_CNatXRNat5ArrayIG_EUarray_common$K1_1TE>>")
!349 = !{!350, !439, !481, !485, !488, !491}
!350 = !DIDerivedType(tag: DW_TAG_inheritance, scope: !348, baseType: !351, extraData: i32 0)
!351 = !DIDerivedType(tag: DW_TAG_typedef, name: "Equal<std.core::Array<$G_T>>", file: !199, baseType: !352)
!352 = distinct !DICompositeType(tag: DW_TAG_class_type, name: "Interface$Equal<std.core::Array<$G_T>>", scope: !193, file: !199, line: 11, size: 64, flags: DIFlagTypePassByReference, elements: !353, identifier: "Class-_CNat5EqualIG_E<Struct-_CNat5ArrayIG_E<Generic-_CNatXRNat5ArrayIG_EUarray_common$K1_1TE>>")
!353 = !{!354, !373, !392, !411}
!354 = !DISubprogram(name: "==", linkageName: "_CNat5EqualIG_EeqHG_", scope: !352, file: !199, type: !355, virtualIndex: 0, flags: DIFlagPrototyped, spFlags: DISPFlagPureVirtual)
!355 = !DISubroutineType(types: !356)
!356 = !{!209, !357, !358}
!357 = !DIDerivedType(tag: DW_TAG_ptr_to_member_type, baseType: !352, align: 64, flags: DIFlagArtificial | DIFlagObjectPointer, extraData: !352)
!358 = distinct !DICompositeType(tag: DW_TAG_structure_type, name: "Array<$G_T>", scope: !193, file: !269, line: 81, size: 192, align: 8, elements: !359, identifier: "$0_Struct-_CNat5ArrayIG_E<Generic-_CNatXRNat5ArrayIG_EUarray_common$K1_1TE>")
!359 = !{!360, !361, !362, !363, !370, !372}
!360 = !DIDerivedType(tag: DW_TAG_inheritance, scope: !358, baseType: !273, extraData: i32 0)
!361 = !DIDerivedType(tag: DW_TAG_inheritance, scope: !358, baseType: !218, extraData: i32 0)
!362 = !DIDerivedType(tag: DW_TAG_inheritance, scope: !358, baseType: !348, extraData: i32 0)
!363 = !DIDerivedType(tag: DW_TAG_member, name: "rawptr", scope: !358, file: !269, line: 1, baseType: !364, size: 64, align: 8)
!364 = !DIDerivedType(tag: DW_TAG_pointer_type, baseType: !365, size: 64, dwarfAddressSpace: 0)
!365 = !DIDerivedType(tag: DW_TAG_const_type, baseType: !366)
!366 = distinct !DICompositeType(tag: DW_TAG_structure_type, name: "RawArray<$G_T>", file: !100, size: 192, elements: !367, identifier: "RawArray<Generic-_CNatXRNat5ArrayIG_EUarray_common$K1_1TE>")
!367 = !{!368}
!368 = !DIDerivedType(tag: DW_TAG_member, name: "$ti", scope: !366, file: !100, baseType: !369, size: 64)
!369 = !DIDerivedType(tag: DW_TAG_pointer_type, baseType: !173, size: 64, dwarfAddressSpace: 0)
!370 = !DIDerivedType(tag: DW_TAG_member, name: "start", scope: !358, file: !269, line: 1, baseType: !371, size: 64, align: 8, offset: 64)
!371 = !DIDerivedType(tag: DW_TAG_const_type, baseType: !172)
!372 = !DIDerivedType(tag: DW_TAG_member, name: "len", scope: !358, file: !269, line: 1, baseType: !371, size: 64, align: 8, offset: 128)
!373 = !DISubprogram(name: "==", linkageName: "_CNat5EqualIG_EeqHWLEG_QLE", scope: !352, file: !199, type: !374, flags: DIFlagPrototyped, spFlags: 0)
!374 = !DISubroutineType(types: !375)
!375 = !{!209, !357, !376}
!376 = distinct !DICompositeType(tag: DW_TAG_structure_type, name: "Array<$G_T>", scope: !193, file: !269, line: 81, size: 192, align: 8, elements: !377, identifier: "$0_Struct-_CNat5ArrayIG_E<Generic-_CNatXRNat5ArrayIG_EUarray_common$K1_1TE> @local!")
!377 = !{!378, !379, !380, !381, !387, !391}
!378 = !DIDerivedType(tag: DW_TAG_inheritance, scope: !376, baseType: !273, extraData: i32 0)
!379 = !DIDerivedType(tag: DW_TAG_inheritance, scope: !376, baseType: !218, extraData: i32 0)
!380 = !DIDerivedType(tag: DW_TAG_inheritance, scope: !376, baseType: !348, extraData: i32 0)
!381 = !DIDerivedType(tag: DW_TAG_member, name: "rawptr", scope: !376, file: !269, line: 1, baseType: !382, size: 64, align: 8)
!382 = !DIDerivedType(tag: DW_TAG_pointer_type, baseType: !383, size: 64, dwarfAddressSpace: 0)
!383 = !DIDerivedType(tag: DW_TAG_const_type, baseType: !384)
!384 = distinct !DICompositeType(tag: DW_TAG_structure_type, name: "RawArray<$G_T>", file: !100, size: 192, elements: !385, identifier: "RawArray<Generic-_CNatXRNat5ArrayIG_EUarray_common$K1_1TE> @local!")
!385 = !{!386}
!386 = !DIDerivedType(tag: DW_TAG_member, name: "$ti", scope: !384, file: !100, baseType: !369, size: 64)
!387 = !DIDerivedType(tag: DW_TAG_member, name: "start", scope: !376, file: !269, line: 1, baseType: !388, size: 64, align: 8, offset: 64)
!388 = !DIDerivedType(tag: DW_TAG_const_type, baseType: !389)
!389 = !DIDerivedType(tag: DW_TAG_typedef, name: "Int64 @local!", file: !100, baseType: !390)
!390 = !DIBasicType(name: "Int64 @local!", size: 64, encoding: DW_ATE_signed)
!391 = !DIDerivedType(tag: DW_TAG_member, name: "len", scope: !376, file: !269, line: 1, baseType: !388, size: 64, align: 8, offset: 128)
!392 = !DISubprogram(name: "==", linkageName: "_CNat5EqualIG_EeqHWlEG_QlE", scope: !352, file: !199, type: !393, flags: DIFlagPrototyped, spFlags: 0)
!393 = !DISubroutineType(types: !394)
!394 = !{!209, !357, !395}
!395 = distinct !DICompositeType(tag: DW_TAG_structure_type, name: "Array<$G_T>", scope: !193, file: !269, line: 81, size: 192, align: 8, elements: !396, identifier: "$0_Struct-_CNat5ArrayIG_E<Generic-_CNatXRNat5ArrayIG_EUarray_common$K1_1TE> @local?")
!396 = !{!397, !398, !399, !400, !406, !410}
!397 = !DIDerivedType(tag: DW_TAG_inheritance, scope: !395, baseType: !273, extraData: i32 0)
!398 = !DIDerivedType(tag: DW_TAG_inheritance, scope: !395, baseType: !218, extraData: i32 0)
!399 = !DIDerivedType(tag: DW_TAG_inheritance, scope: !395, baseType: !348, extraData: i32 0)
!400 = !DIDerivedType(tag: DW_TAG_member, name: "rawptr", scope: !395, file: !269, line: 1, baseType: !401, size: 64, align: 8)
!401 = !DIDerivedType(tag: DW_TAG_pointer_type, baseType: !402, size: 64, dwarfAddressSpace: 0)
!402 = !DIDerivedType(tag: DW_TAG_const_type, baseType: !403)
!403 = distinct !DICompositeType(tag: DW_TAG_structure_type, name: "RawArray<$G_T>", file: !100, size: 192, elements: !404, identifier: "RawArray<Generic-_CNatXRNat5ArrayIG_EUarray_common$K1_1TE> @local?")
!404 = !{!405}
!405 = !DIDerivedType(tag: DW_TAG_member, name: "$ti", scope: !403, file: !100, baseType: !369, size: 64)
!406 = !DIDerivedType(tag: DW_TAG_member, name: "start", scope: !395, file: !269, line: 1, baseType: !407, size: 64, align: 8, offset: 64)
!407 = !DIDerivedType(tag: DW_TAG_const_type, baseType: !408)
!408 = !DIDerivedType(tag: DW_TAG_typedef, name: "Int64 @local?", file: !100, baseType: !409)
!409 = !DIBasicType(name: "Int64 @local?", size: 64, encoding: DW_ATE_signed)
!410 = !DIDerivedType(tag: DW_TAG_member, name: "len", scope: !395, file: !269, line: 1, baseType: !407, size: 64, align: 8, offset: 128)
!411 = !DISubprogram(name: "$GetGenericDef", linkageName: "$GetGenericDef", scope: !352, file: !100, type: !412, flags: DIFlagPrototyped, spFlags: 0)
!412 = !DISubroutineType(types: !413)
!413 = !{!414}
!414 = !DIDerivedType(tag: DW_TAG_typedef, name: "Equal<$G_T>", file: !199, baseType: !415)
!415 = distinct !DICompositeType(tag: DW_TAG_class_type, name: "Interface$Equal<$G_T>", scope: !193, file: !199, line: 11, size: 64, flags: DIFlagTypePassByReference, elements: !416, identifier: "Class-_CNat5EqualIG_E<Generic-_CNat5EqualIG_E1TE>")
!416 = !{!417, !424, !430, !436}
!417 = !DISubprogram(name: "==", linkageName: "_CNat5EqualIG_EeqHG_", scope: !415, file: !199, type: !418, virtualIndex: 0, flags: DIFlagPrototyped, spFlags: DISPFlagPureVirtual)
!418 = !DISubroutineType(types: !419)
!419 = !{!209, !420, !421}
!420 = !DIDerivedType(tag: DW_TAG_ptr_to_member_type, baseType: !415, align: 64, flags: DIFlagArtificial | DIFlagObjectPointer, extraData: !415)
!421 = distinct !DICompositeType(tag: DW_TAG_structure_type, name: "$G_T", file: !100, size: 64, elements: !422, identifier: "_CNat5EqualIG_E1TE")
!422 = !{!423}
!423 = !DIDerivedType(tag: DW_TAG_member, name: "$ti", scope: !421, file: !100, baseType: !369, size: 64)
!424 = !DISubprogram(name: "==", linkageName: "_CNat5EqualIG_EeqHWLEG_QLE", scope: !415, file: !199, type: !425, flags: DIFlagPrototyped, spFlags: 0)
!425 = !DISubroutineType(types: !426)
!426 = !{!209, !420, !427}
!427 = distinct !DICompositeType(tag: DW_TAG_structure_type, name: "$G_T", file: !100, size: 64, elements: !428, identifier: "_CNat5EqualIG_E1TE")
!428 = !{!429}
!429 = !DIDerivedType(tag: DW_TAG_member, name: "$ti", scope: !427, file: !100, baseType: !369, size: 64)
!430 = !DISubprogram(name: "==", linkageName: "_CNat5EqualIG_EeqHWlEG_QlE", scope: !415, file: !199, type: !431, flags: DIFlagPrototyped, spFlags: 0)
!431 = !DISubroutineType(types: !432)
!432 = !{!209, !420, !433}
!433 = distinct !DICompositeType(tag: DW_TAG_structure_type, name: "$G_T", file: !100, size: 64, elements: !434, identifier: "_CNat5EqualIG_E1TE")
!434 = !{!435}
!435 = !DIDerivedType(tag: DW_TAG_member, name: "$ti", scope: !433, file: !100, baseType: !369, size: 64)
!436 = !DISubprogram(name: "$GetGenericDef", linkageName: "$GetGenericDef", scope: !415, file: !100, type: !437, flags: DIFlagPrototyped, spFlags: 0)
!437 = !DISubroutineType(types: !438)
!438 = !{!415}
!439 = !DIDerivedType(tag: DW_TAG_inheritance, scope: !348, baseType: !440, extraData: i32 0)
!440 = !DIDerivedType(tag: DW_TAG_typedef, name: "NotEqual<std.core::Array<$G_T>>", file: !199, baseType: !441)
!441 = distinct !DICompositeType(tag: DW_TAG_class_type, name: "Interface$NotEqual<std.core::Array<$G_T>>", scope: !193, file: !199, line: 25, size: 64, flags: DIFlagTypePassByReference, elements: !442, identifier: "Class-_CNat8NotEqualIG_E<Struct-_CNat5ArrayIG_E<Generic-_CNatXRNat5ArrayIG_EUarray_common$K1_1TE>>")
!442 = !{!443, !447, !450, !453}
!443 = !DISubprogram(name: "!=", linkageName: "_CNat8NotEqualIG_EneHG_", scope: !441, file: !199, type: !444, virtualIndex: 0, flags: DIFlagPrototyped, spFlags: DISPFlagPureVirtual)
!444 = !DISubroutineType(types: !445)
!445 = !{!209, !446, !358}
!446 = !DIDerivedType(tag: DW_TAG_ptr_to_member_type, baseType: !441, align: 64, flags: DIFlagArtificial | DIFlagObjectPointer, extraData: !441)
!447 = !DISubprogram(name: "!=", linkageName: "_CNat8NotEqualIG_EneHWLEG_QLE", scope: !441, file: !199, type: !448, flags: DIFlagPrototyped, spFlags: 0)
!448 = !DISubroutineType(types: !449)
!449 = !{!209, !446, !376}
!450 = !DISubprogram(name: "!=", linkageName: "_CNat8NotEqualIG_EneHWlEG_QlE", scope: !441, file: !199, type: !451, flags: DIFlagPrototyped, spFlags: 0)
!451 = !DISubroutineType(types: !452)
!452 = !{!209, !446, !395}
!453 = !DISubprogram(name: "$GetGenericDef", linkageName: "$GetGenericDef", scope: !441, file: !100, type: !454, flags: DIFlagPrototyped, spFlags: 0)
!454 = !DISubroutineType(types: !455)
!455 = !{!456}
!456 = !DIDerivedType(tag: DW_TAG_typedef, name: "NotEqual<$G_T>", file: !199, baseType: !457)
!457 = distinct !DICompositeType(tag: DW_TAG_class_type, name: "Interface$NotEqual<$G_T>", scope: !193, file: !199, line: 25, size: 64, flags: DIFlagTypePassByReference, elements: !458, identifier: "Class-_CNat8NotEqualIG_E<Generic-_CNat8NotEqualIG_E1TE>")
!458 = !{!459, !466, !472, !478}
!459 = !DISubprogram(name: "!=", linkageName: "_CNat8NotEqualIG_EneHG_", scope: !457, file: !199, type: !460, virtualIndex: 0, flags: DIFlagPrototyped, spFlags: DISPFlagPureVirtual)
!460 = !DISubroutineType(types: !461)
!461 = !{!209, !462, !463}
!462 = !DIDerivedType(tag: DW_TAG_ptr_to_member_type, baseType: !457, align: 64, flags: DIFlagArtificial | DIFlagObjectPointer, extraData: !457)
!463 = distinct !DICompositeType(tag: DW_TAG_structure_type, name: "$G_T", file: !100, size: 64, elements: !464, identifier: "_CNat8NotEqualIG_E1TE")
!464 = !{!465}
!465 = !DIDerivedType(tag: DW_TAG_member, name: "$ti", scope: !463, file: !100, baseType: !369, size: 64)
!466 = !DISubprogram(name: "!=", linkageName: "_CNat8NotEqualIG_EneHWLEG_QLE", scope: !457, file: !199, type: !467, flags: DIFlagPrototyped, spFlags: 0)
!467 = !DISubroutineType(types: !468)
!468 = !{!209, !462, !469}
!469 = distinct !DICompositeType(tag: DW_TAG_structure_type, name: "$G_T", file: !100, size: 64, elements: !470, identifier: "_CNat8NotEqualIG_E1TE")
!470 = !{!471}
!471 = !DIDerivedType(tag: DW_TAG_member, name: "$ti", scope: !469, file: !100, baseType: !369, size: 64)
!472 = !DISubprogram(name: "!=", linkageName: "_CNat8NotEqualIG_EneHWlEG_QlE", scope: !457, file: !199, type: !473, flags: DIFlagPrototyped, spFlags: 0)
!473 = !DISubroutineType(types: !474)
!474 = !{!209, !462, !475}
!475 = distinct !DICompositeType(tag: DW_TAG_structure_type, name: "$G_T", file: !100, size: 64, elements: !476, identifier: "_CNat8NotEqualIG_E1TE")
!476 = !{!477}
!477 = !DIDerivedType(tag: DW_TAG_member, name: "$ti", scope: !475, file: !100, baseType: !369, size: 64)
!478 = !DISubprogram(name: "$GetGenericDef", linkageName: "$GetGenericDef", scope: !457, file: !100, type: !479, flags: DIFlagPrototyped, spFlags: 0)
!479 = !DISubroutineType(types: !480)
!480 = !{!457}
!481 = !DISubprogram(name: "!=", linkageName: "_CNat9EquatableIG_EneHG_", scope: !348, file: !199, type: !482, flags: DIFlagPrototyped, spFlags: 0)
!482 = !DISubroutineType(types: !483)
!483 = !{!209, !484, !358}
!484 = !DIDerivedType(tag: DW_TAG_ptr_to_member_type, baseType: !348, align: 64, flags: DIFlagArtificial | DIFlagObjectPointer, extraData: !348)
!485 = !DISubprogram(name: "!=", linkageName: "_CNat9EquatableIG_EneHWLEG_QLE", scope: !348, file: !199, type: !486, flags: DIFlagPrototyped, spFlags: 0)
!486 = !DISubroutineType(types: !487)
!487 = !{!209, !484, !376}
!488 = !DISubprogram(name: "!=", linkageName: "_CNat9EquatableIG_EneHWlEG_QlE", scope: !348, file: !199, type: !489, flags: DIFlagPrototyped, spFlags: 0)
!489 = !DISubroutineType(types: !490)
!490 = !{!209, !484, !395}
!491 = !DISubprogram(name: "$GetGenericDef", linkageName: "$GetGenericDef", scope: !348, file: !100, type: !492, flags: DIFlagPrototyped, spFlags: 0)
!492 = !DISubroutineType(types: !493)
!493 = !{!494}
!494 = !DIDerivedType(tag: DW_TAG_typedef, name: "Equatable<$G_T>", file: !199, baseType: !495)
!495 = distinct !DICompositeType(tag: DW_TAG_class_type, name: "Interface$Equatable<$G_T>", scope: !193, file: !199, line: 39, size: 64, flags: DIFlagTypePassByReference, elements: !496, identifier: "Class-_CNat9EquatableIG_E<Generic-_CNat9EquatableIG_E1TE>")
!496 = !{!497, !521, !536, !540, !543, !546}
!497 = !DIDerivedType(tag: DW_TAG_inheritance, scope: !495, baseType: !498, extraData: i32 0)
!498 = !DIDerivedType(tag: DW_TAG_typedef, name: "Equal<$G_T>", file: !199, baseType: !499)
!499 = distinct !DICompositeType(tag: DW_TAG_class_type, name: "Interface$Equal<$G_T>", scope: !193, file: !199, line: 11, size: 64, flags: DIFlagTypePassByReference, elements: !500, identifier: "Class-_CNat5EqualIG_E<Generic-_CNat9EquatableIG_E1TE>")
!500 = !{!501, !508, !514, !520}
!501 = !DISubprogram(name: "==", linkageName: "_CNat5EqualIG_EeqHG_", scope: !499, file: !199, type: !502, virtualIndex: 0, flags: DIFlagPrototyped, spFlags: DISPFlagPureVirtual)
!502 = !DISubroutineType(types: !503)
!503 = !{!209, !504, !505}
!504 = !DIDerivedType(tag: DW_TAG_ptr_to_member_type, baseType: !499, align: 64, flags: DIFlagArtificial | DIFlagObjectPointer, extraData: !499)
!505 = distinct !DICompositeType(tag: DW_TAG_structure_type, name: "$G_T", file: !100, size: 64, elements: !506, identifier: "_CNat9EquatableIG_E1TE")
!506 = !{!507}
!507 = !DIDerivedType(tag: DW_TAG_member, name: "$ti", scope: !505, file: !100, baseType: !369, size: 64)
!508 = !DISubprogram(name: "==", linkageName: "_CNat5EqualIG_EeqHWLEG_QLE", scope: !499, file: !199, type: !509, flags: DIFlagPrototyped, spFlags: 0)
!509 = !DISubroutineType(types: !510)
!510 = !{!209, !504, !511}
!511 = distinct !DICompositeType(tag: DW_TAG_structure_type, name: "$G_T", file: !100, size: 64, elements: !512, identifier: "_CNat9EquatableIG_E1TE")
!512 = !{!513}
!513 = !DIDerivedType(tag: DW_TAG_member, name: "$ti", scope: !511, file: !100, baseType: !369, size: 64)
!514 = !DISubprogram(name: "==", linkageName: "_CNat5EqualIG_EeqHWlEG_QlE", scope: !499, file: !199, type: !515, flags: DIFlagPrototyped, spFlags: 0)
!515 = !DISubroutineType(types: !516)
!516 = !{!209, !504, !517}
!517 = distinct !DICompositeType(tag: DW_TAG_structure_type, name: "$G_T", file: !100, size: 64, elements: !518, identifier: "_CNat9EquatableIG_E1TE")
!518 = !{!519}
!519 = !DIDerivedType(tag: DW_TAG_member, name: "$ti", scope: !517, file: !100, baseType: !369, size: 64)
!520 = !DISubprogram(name: "$GetGenericDef", linkageName: "$GetGenericDef", scope: !499, file: !100, type: !412, flags: DIFlagPrototyped, spFlags: 0)
!521 = !DIDerivedType(tag: DW_TAG_inheritance, scope: !495, baseType: !522, extraData: i32 0)
!522 = !DIDerivedType(tag: DW_TAG_typedef, name: "NotEqual<$G_T>", file: !199, baseType: !523)
!523 = distinct !DICompositeType(tag: DW_TAG_class_type, name: "Interface$NotEqual<$G_T>", scope: !193, file: !199, line: 25, size: 64, flags: DIFlagTypePassByReference, elements: !524, identifier: "Class-_CNat8NotEqualIG_E<Generic-_CNat9EquatableIG_E1TE>")
!524 = !{!525, !529, !532, !535}
!525 = !DISubprogram(name: "!=", linkageName: "_CNat8NotEqualIG_EneHG_", scope: !523, file: !199, type: !526, virtualIndex: 0, flags: DIFlagPrototyped, spFlags: DISPFlagPureVirtual)
!526 = !DISubroutineType(types: !527)
!527 = !{!209, !528, !505}
!528 = !DIDerivedType(tag: DW_TAG_ptr_to_member_type, baseType: !523, align: 64, flags: DIFlagArtificial | DIFlagObjectPointer, extraData: !523)
!529 = !DISubprogram(name: "!=", linkageName: "_CNat8NotEqualIG_EneHWLEG_QLE", scope: !523, file: !199, type: !530, flags: DIFlagPrototyped, spFlags: 0)
!530 = !DISubroutineType(types: !531)
!531 = !{!209, !528, !511}
!532 = !DISubprogram(name: "!=", linkageName: "_CNat8NotEqualIG_EneHWlEG_QlE", scope: !523, file: !199, type: !533, flags: DIFlagPrototyped, spFlags: 0)
!533 = !DISubroutineType(types: !534)
!534 = !{!209, !528, !517}
!535 = !DISubprogram(name: "$GetGenericDef", linkageName: "$GetGenericDef", scope: !523, file: !100, type: !454, flags: DIFlagPrototyped, spFlags: 0)
!536 = !DISubprogram(name: "!=", linkageName: "_CNat9EquatableIG_EneHG_", scope: !495, file: !199, type: !537, flags: DIFlagPrototyped, spFlags: 0)
!537 = !DISubroutineType(types: !538)
!538 = !{!209, !539, !505}
!539 = !DIDerivedType(tag: DW_TAG_ptr_to_member_type, baseType: !495, align: 64, flags: DIFlagArtificial | DIFlagObjectPointer, extraData: !495)
!540 = !DISubprogram(name: "!=", linkageName: "_CNat9EquatableIG_EneHWLEG_QLE", scope: !495, file: !199, type: !541, flags: DIFlagPrototyped, spFlags: 0)
!541 = !DISubroutineType(types: !542)
!542 = !{!209, !539, !511}
!543 = !DISubprogram(name: "!=", linkageName: "_CNat9EquatableIG_EneHWlEG_QlE", scope: !495, file: !199, type: !544, flags: DIFlagPrototyped, spFlags: 0)
!544 = !DISubroutineType(types: !545)
!545 = !{!209, !539, !517}
!546 = !DISubprogram(name: "$GetGenericDef", linkageName: "$GetGenericDef", scope: !495, file: !100, type: !547, flags: DIFlagPrototyped, spFlags: 0)
!547 = !DISubroutineType(types: !548)
!548 = !{!495}
!549 = !DIDerivedType(tag: DW_TAG_member, name: "rawptr", scope: !342, file: !269, line: 1, baseType: !550, size: 64, align: 8)
!550 = !DIDerivedType(tag: DW_TAG_pointer_type, baseType: !551, size: 64, dwarfAddressSpace: 0)
!551 = !DIDerivedType(tag: DW_TAG_const_type, baseType: !552)
!552 = distinct !DICompositeType(tag: DW_TAG_structure_type, name: "RawArray<$G_T>", file: !100, size: 192, elements: !553, identifier: "RawArray<Generic-_CNatXRNat5ArrayIG_EUarray_common$K_1TE>")
!553 = !{!554}
!554 = !DIDerivedType(tag: DW_TAG_member, name: "$ti", scope: !552, file: !100, baseType: !369, size: 64)
!555 = !DIDerivedType(tag: DW_TAG_member, name: "start", scope: !342, file: !269, line: 1, baseType: !371, size: 64, align: 8, offset: 64)
!556 = !DIDerivedType(tag: DW_TAG_member, name: "len", scope: !342, file: !269, line: 1, baseType: !371, size: 64, align: 8, offset: 128)
!557 = !DISubprogram(name: "isEmpty", linkageName: "_CNat10CollectionIG_E7isEmptyHWlEv", scope: !273, file: !228, type: !337, flags: DIFlagPrototyped, spFlags: 0)
!558 = !DISubprogram(name: "toArray", linkageName: "_CNat10CollectionIG_E7toArrayHWlEv", scope: !273, file: !228, type: !559, flags: DIFlagPrototyped, spFlags: 0)
!559 = !DISubroutineType(types: !560)
!560 = !{!561, !335}
!561 = distinct !DICompositeType(tag: DW_TAG_structure_type, name: "Array<$G_T>", scope: !193, file: !269, line: 81, size: 192, align: 8, elements: !562, identifier: "$0_Struct-_CNat5ArrayIG_E<Generic-_CNatXRNat5ArrayIG_EUarray_common$K_1TE> @local?")
!562 = !{!563, !564, !565, !566, !572, !573}
!563 = !DIDerivedType(tag: DW_TAG_inheritance, scope: !561, baseType: !273, extraData: i32 0)
!564 = !DIDerivedType(tag: DW_TAG_inheritance, scope: !561, baseType: !218, extraData: i32 0)
!565 = !DIDerivedType(tag: DW_TAG_inheritance, scope: !561, baseType: !347, extraData: i32 0)
!566 = !DIDerivedType(tag: DW_TAG_member, name: "rawptr", scope: !561, file: !269, line: 1, baseType: !567, size: 64, align: 8)
!567 = !DIDerivedType(tag: DW_TAG_pointer_type, baseType: !568, size: 64, dwarfAddressSpace: 0)
!568 = !DIDerivedType(tag: DW_TAG_const_type, baseType: !569)
!569 = distinct !DICompositeType(tag: DW_TAG_structure_type, name: "RawArray<$G_T>", file: !100, size: 192, elements: !570, identifier: "RawArray<Generic-_CNatXRNat5ArrayIG_EUarray_common$K_1TE> @local?")
!570 = !{!571}
!571 = !DIDerivedType(tag: DW_TAG_member, name: "$ti", scope: !569, file: !100, baseType: !369, size: 64)
!572 = !DIDerivedType(tag: DW_TAG_member, name: "start", scope: !561, file: !269, line: 1, baseType: !407, size: 64, align: 8, offset: 64)
!573 = !DIDerivedType(tag: DW_TAG_member, name: "len", scope: !561, file: !269, line: 1, baseType: !407, size: 64, align: 8, offset: 128)
!574 = !DISubprogram(name: "toArray", linkageName: "_CNat10CollectionIG_E7toArrayHWLEv", scope: !273, file: !228, type: !575, flags: DIFlagPrototyped, spFlags: 0)
!575 = !DISubroutineType(types: !576)
!576 = !{!577, !335}
!577 = distinct !DICompositeType(tag: DW_TAG_structure_type, name: "Array<$G_T>", scope: !193, file: !269, line: 81, size: 192, align: 8, elements: !578, identifier: "$0_Struct-_CNat5ArrayIG_E<Generic-_CNatXRNat5ArrayIG_EUarray_common$K_1TE> @local!")
!578 = !{!579, !580, !581, !582, !588, !589}
!579 = !DIDerivedType(tag: DW_TAG_inheritance, scope: !577, baseType: !273, extraData: i32 0)
!580 = !DIDerivedType(tag: DW_TAG_inheritance, scope: !577, baseType: !218, extraData: i32 0)
!581 = !DIDerivedType(tag: DW_TAG_inheritance, scope: !577, baseType: !347, extraData: i32 0)
!582 = !DIDerivedType(tag: DW_TAG_member, name: "rawptr", scope: !577, file: !269, line: 1, baseType: !583, size: 64, align: 8)
!583 = !DIDerivedType(tag: DW_TAG_pointer_type, baseType: !584, size: 64, dwarfAddressSpace: 0)
!584 = !DIDerivedType(tag: DW_TAG_const_type, baseType: !585)
!585 = distinct !DICompositeType(tag: DW_TAG_structure_type, name: "RawArray<$G_T>", file: !100, size: 192, elements: !586, identifier: "RawArray<Generic-_CNatXRNat5ArrayIG_EUarray_common$K_1TE> @local!")
!586 = !{!587}
!587 = !DIDerivedType(tag: DW_TAG_member, name: "$ti", scope: !585, file: !100, baseType: !369, size: 64)
!588 = !DIDerivedType(tag: DW_TAG_member, name: "start", scope: !577, file: !269, line: 1, baseType: !388, size: 64, align: 8, offset: 64)
!589 = !DIDerivedType(tag: DW_TAG_member, name: "len", scope: !577, file: !269, line: 1, baseType: !388, size: 64, align: 8, offset: 128)
!590 = !DISubprogram(name: "$GetGenericDef", linkageName: "$GetGenericDef", scope: !273, file: !100, type: !591, flags: DIFlagPrototyped, spFlags: 0)
!591 = !DISubroutineType(types: !592)
!592 = !{!593}
!593 = !DIDerivedType(tag: DW_TAG_typedef, name: "Collection<$G_T>", file: !228, baseType: !594)
!594 = distinct !DICompositeType(tag: DW_TAG_class_type, name: "Interface$Collection<$G_T>", scope: !193, file: !228, line: 18, size: 64, flags: DIFlagTypePassByReference, elements: !595, identifier: "Class-_CNat10CollectionIG_E<Generic-_CNat10CollectionIG_E1TE>")
!595 = !{!596, !623, !627, !630, !646, !647, !663, !679}
!596 = !DIDerivedType(tag: DW_TAG_inheritance, scope: !594, baseType: !597, extraData: i32 0)
!597 = !DIDerivedType(tag: DW_TAG_typedef, name: "Iterable<$G_T>", file: !233, baseType: !598)
!598 = distinct !DICompositeType(tag: DW_TAG_class_type, name: "Interface$Iterable<$G_T>", scope: !193, file: !233, line: 14, size: 64, flags: DIFlagTypePassByReference, elements: !599, identifier: "Class-_CNat8IterableIG_E<Generic-_CNat10CollectionIG_E1TE>")
!599 = !{!600, !608, !615, !622}
!600 = !DISubprogram(name: "iterator", linkageName: "_CNat8IterableIG_E8iteratorHv", scope: !598, file: !233, type: !601, virtualIndex: 0, flags: DIFlagPrototyped, spFlags: DISPFlagPureVirtual)
!601 = !DISubroutineType(types: !602)
!602 = !{!603, !607}
!603 = distinct !DICompositeType(tag: DW_TAG_class_type, name: "Iterator<$G_T>", scope: !193, file: !233, line: 31, size: 64, flags: DIFlagTypePassByReference, elements: !604, identifier: "Class-_CNat8IteratorIG_E<Generic-_CNat10CollectionIG_E1TE>")
!604 = !{!605, !606}
!605 = !DIDerivedType(tag: DW_TAG_inheritance, scope: !603, baseType: !188, extraData: i32 0)
!606 = !DIDerivedType(tag: DW_TAG_inheritance, scope: !603, baseType: !598, extraData: i32 0)
!607 = !DIDerivedType(tag: DW_TAG_ptr_to_member_type, baseType: !598, align: 64, flags: DIFlagArtificial | DIFlagObjectPointer, extraData: !598)
!608 = !DISubprogram(name: "iterator", linkageName: "_CNat8IterableIG_E8iteratorHWLEv", scope: !598, file: !233, type: !609, flags: DIFlagPrototyped, spFlags: 0)
!609 = !DISubroutineType(types: !610)
!610 = !{!611, !607}
!611 = distinct !DICompositeType(tag: DW_TAG_class_type, name: "Iterator<$G_T>", scope: !193, file: !233, line: 31, size: 64, flags: DIFlagTypePassByReference, elements: !612, identifier: "Class-_CNat8IteratorIG_E<Generic-_CNat10CollectionIG_E1TE> @local!")
!612 = !{!613, !614}
!613 = !DIDerivedType(tag: DW_TAG_inheritance, scope: !611, baseType: !188, extraData: i32 0)
!614 = !DIDerivedType(tag: DW_TAG_inheritance, scope: !611, baseType: !598, extraData: i32 0)
!615 = !DISubprogram(name: "iterator", linkageName: "_CNat8IterableIG_E8iteratorHWlEv", scope: !598, file: !233, type: !616, flags: DIFlagPrototyped, spFlags: 0)
!616 = !DISubroutineType(types: !617)
!617 = !{!618, !607}
!618 = distinct !DICompositeType(tag: DW_TAG_class_type, name: "Iterator<$G_T>", scope: !193, file: !233, line: 31, size: 64, flags: DIFlagTypePassByReference, elements: !619, identifier: "Class-_CNat8IteratorIG_E<Generic-_CNat10CollectionIG_E1TE> @local?")
!619 = !{!620, !621}
!620 = !DIDerivedType(tag: DW_TAG_inheritance, scope: !618, baseType: !188, extraData: i32 0)
!621 = !DIDerivedType(tag: DW_TAG_inheritance, scope: !618, baseType: !598, extraData: i32 0)
!622 = !DISubprogram(name: "$GetGenericDef", linkageName: "$GetGenericDef", scope: !598, file: !100, type: !302, flags: DIFlagPrototyped, spFlags: 0)
!623 = !DISubprogram(name: "$sizeget", linkageName: "_CNat10CollectionIG_E4sizepgHv", scope: !594, file: !228, type: !624, virtualIndex: 0, flags: DIFlagPrototyped, spFlags: DISPFlagPureVirtual)
!624 = !DISubroutineType(types: !625)
!625 = !{!172, !626}
!626 = !DIDerivedType(tag: DW_TAG_ptr_to_member_type, baseType: !594, align: 64, flags: DIFlagArtificial | DIFlagObjectPointer, extraData: !594)
!627 = !DISubprogram(name: "isEmpty", linkageName: "_CNat10CollectionIG_E7isEmptyHv", scope: !594, file: !228, type: !628, virtualIndex: 0, flags: DIFlagPrototyped, spFlags: DISPFlagPureVirtual)
!628 = !DISubroutineType(types: !629)
!629 = !{!209, !626}
!630 = !DISubprogram(name: "toArray", linkageName: "_CNat10CollectionIG_E7toArrayHv", scope: !594, file: !228, type: !631, flags: DIFlagPrototyped, spFlags: 0)
!631 = !DISubroutineType(types: !632)
!632 = !{!633, !626}
!633 = distinct !DICompositeType(tag: DW_TAG_structure_type, name: "Array<$G_T>", scope: !193, file: !269, line: 81, size: 192, align: 8, elements: !634, identifier: "$0_Struct-_CNat5ArrayIG_E<Generic-_CNat10CollectionIG_E1TE>")
!634 = !{!635, !636, !637, !638, !644, !645}
!635 = !DIDerivedType(tag: DW_TAG_inheritance, scope: !633, baseType: !273, extraData: i32 0)
!636 = !DIDerivedType(tag: DW_TAG_inheritance, scope: !633, baseType: !218, extraData: i32 0)
!637 = !DIDerivedType(tag: DW_TAG_inheritance, scope: !633, baseType: !347, extraData: i32 0)
!638 = !DIDerivedType(tag: DW_TAG_member, name: "rawptr", scope: !633, file: !269, line: 1, baseType: !639, size: 64, align: 8)
!639 = !DIDerivedType(tag: DW_TAG_pointer_type, baseType: !640, size: 64, dwarfAddressSpace: 0)
!640 = !DIDerivedType(tag: DW_TAG_const_type, baseType: !641)
!641 = distinct !DICompositeType(tag: DW_TAG_structure_type, name: "RawArray<$G_T>", file: !100, size: 192, elements: !642, identifier: "RawArray<Generic-_CNat10CollectionIG_E1TE>")
!642 = !{!643}
!643 = !DIDerivedType(tag: DW_TAG_member, name: "$ti", scope: !641, file: !100, baseType: !369, size: 64)
!644 = !DIDerivedType(tag: DW_TAG_member, name: "start", scope: !633, file: !269, line: 1, baseType: !371, size: 64, align: 8, offset: 64)
!645 = !DIDerivedType(tag: DW_TAG_member, name: "len", scope: !633, file: !269, line: 1, baseType: !371, size: 64, align: 8, offset: 128)
!646 = !DISubprogram(name: "isEmpty", linkageName: "_CNat10CollectionIG_E7isEmptyHWlEv", scope: !594, file: !228, type: !628, flags: DIFlagPrototyped, spFlags: 0)
!647 = !DISubprogram(name: "toArray", linkageName: "_CNat10CollectionIG_E7toArrayHWlEv", scope: !594, file: !228, type: !648, flags: DIFlagPrototyped, spFlags: 0)
!648 = !DISubroutineType(types: !649)
!649 = !{!650, !626}
!650 = distinct !DICompositeType(tag: DW_TAG_structure_type, name: "Array<$G_T>", scope: !193, file: !269, line: 81, size: 192, align: 8, elements: !651, identifier: "$0_Struct-_CNat5ArrayIG_E<Generic-_CNat10CollectionIG_E1TE> @local?")
!651 = !{!652, !653, !654, !655, !661, !662}
!652 = !DIDerivedType(tag: DW_TAG_inheritance, scope: !650, baseType: !273, extraData: i32 0)
!653 = !DIDerivedType(tag: DW_TAG_inheritance, scope: !650, baseType: !218, extraData: i32 0)
!654 = !DIDerivedType(tag: DW_TAG_inheritance, scope: !650, baseType: !347, extraData: i32 0)
!655 = !DIDerivedType(tag: DW_TAG_member, name: "rawptr", scope: !650, file: !269, line: 1, baseType: !656, size: 64, align: 8)
!656 = !DIDerivedType(tag: DW_TAG_pointer_type, baseType: !657, size: 64, dwarfAddressSpace: 0)
!657 = !DIDerivedType(tag: DW_TAG_const_type, baseType: !658)
!658 = distinct !DICompositeType(tag: DW_TAG_structure_type, name: "RawArray<$G_T>", file: !100, size: 192, elements: !659, identifier: "RawArray<Generic-_CNat10CollectionIG_E1TE> @local?")
!659 = !{!660}
!660 = !DIDerivedType(tag: DW_TAG_member, name: "$ti", scope: !658, file: !100, baseType: !369, size: 64)
!661 = !DIDerivedType(tag: DW_TAG_member, name: "start", scope: !650, file: !269, line: 1, baseType: !407, size: 64, align: 8, offset: 64)
!662 = !DIDerivedType(tag: DW_TAG_member, name: "len", scope: !650, file: !269, line: 1, baseType: !407, size: 64, align: 8, offset: 128)
!663 = !DISubprogram(name: "toArray", linkageName: "_CNat10CollectionIG_E7toArrayHWLEv", scope: !594, file: !228, type: !664, flags: DIFlagPrototyped, spFlags: 0)
!664 = !DISubroutineType(types: !665)
!665 = !{!666, !626}
!666 = distinct !DICompositeType(tag: DW_TAG_structure_type, name: "Array<$G_T>", scope: !193, file: !269, line: 81, size: 192, align: 8, elements: !667, identifier: "$0_Struct-_CNat5ArrayIG_E<Generic-_CNat10CollectionIG_E1TE> @local!")
!667 = !{!668, !669, !670, !671, !677, !678}
!668 = !DIDerivedType(tag: DW_TAG_inheritance, scope: !666, baseType: !273, extraData: i32 0)
!669 = !DIDerivedType(tag: DW_TAG_inheritance, scope: !666, baseType: !218, extraData: i32 0)
!670 = !DIDerivedType(tag: DW_TAG_inheritance, scope: !666, baseType: !347, extraData: i32 0)
!671 = !DIDerivedType(tag: DW_TAG_member, name: "rawptr", scope: !666, file: !269, line: 1, baseType: !672, size: 64, align: 8)
!672 = !DIDerivedType(tag: DW_TAG_pointer_type, baseType: !673, size: 64, dwarfAddressSpace: 0)
!673 = !DIDerivedType(tag: DW_TAG_const_type, baseType: !674)
!674 = distinct !DICompositeType(tag: DW_TAG_structure_type, name: "RawArray<$G_T>", file: !100, size: 192, elements: !675, identifier: "RawArray<Generic-_CNat10CollectionIG_E1TE> @local!")
!675 = !{!676}
!676 = !DIDerivedType(tag: DW_TAG_member, name: "$ti", scope: !674, file: !100, baseType: !369, size: 64)
!677 = !DIDerivedType(tag: DW_TAG_member, name: "start", scope: !666, file: !269, line: 1, baseType: !388, size: 64, align: 8, offset: 64)
!678 = !DIDerivedType(tag: DW_TAG_member, name: "len", scope: !666, file: !269, line: 1, baseType: !388, size: 64, align: 8, offset: 128)
!679 = !DISubprogram(name: "$GetGenericDef", linkageName: "$GetGenericDef", scope: !594, file: !100, type: !680, flags: DIFlagPrototyped, spFlags: 0)
!680 = !DISubroutineType(types: !681)
!681 = !{!594}
!682 = !DIDerivedType(tag: DW_TAG_inheritance, scope: !268, baseType: !218, extraData: i32 0)
!683 = !DIDerivedType(tag: DW_TAG_inheritance, scope: !268, baseType: !347, extraData: i32 0)
!684 = !DIDerivedType(tag: DW_TAG_member, name: "rawptr", scope: !268, file: !269, line: 1, baseType: !685, size: 64, align: 8)
!685 = !DIDerivedType(tag: DW_TAG_pointer_type, baseType: !686, size: 64, dwarfAddressSpace: 0)
!686 = !DIDerivedType(tag: DW_TAG_const_type, baseType: !687)
!687 = distinct !DICompositeType(tag: DW_TAG_structure_type, name: "RawArray<UInt8>", file: !100, size: 136, elements: !688, identifier: "RawArray<UInt8>")
!688 = !{!689, !690, !692}
!689 = !DIDerivedType(tag: DW_TAG_member, name: "$ti", scope: !687, file: !100, baseType: !369, size: 64, flags: DIFlagArtificial)
!690 = !DIDerivedType(tag: DW_TAG_member, name: "size", scope: !687, file: !100, baseType: !691, size: 64, offset: 64)
!691 = !DIBasicType(name: "Int64", size: 64, encoding: DW_ATE_unsigned)
!692 = !DIDerivedType(tag: DW_TAG_member, name: "elements", scope: !687, file: !100, baseType: !153, size: 8, align: 8, offset: 128)
!693 = !DIDerivedType(tag: DW_TAG_member, name: "start", scope: !268, file: !269, line: 1, baseType: !371, size: 64, align: 8, offset: 64)
!694 = !DIDerivedType(tag: DW_TAG_member, name: "len", scope: !268, file: !269, line: 1, baseType: !371, size: 64, align: 8, offset: 128)
!695 = !DISubprogram(name: "isEmpty", linkageName: "_CNat10CollectionIG_E7isEmptyHWlEv", scope: !229, file: !228, type: !263, flags: DIFlagPrototyped, spFlags: 0)
!696 = !DISubprogram(name: "toArray", linkageName: "_CNat10CollectionIG_E7toArrayHWlEv", scope: !229, file: !228, type: !697, flags: DIFlagPrototyped, spFlags: 0)
!697 = !DISubroutineType(types: !698)
!698 = !{!699, !261}
!699 = distinct !DICompositeType(tag: DW_TAG_structure_type, name: "Array<UInt8>", scope: !193, file: !269, line: 81, size: 192, align: 8, elements: !700, identifier: "$0_Struct-_CNat5ArrayIG_E<UInt8> @local?")
!700 = !{!701, !702, !703, !704, !712, !713}
!701 = !DIDerivedType(tag: DW_TAG_inheritance, scope: !699, baseType: !272, extraData: i32 0)
!702 = !DIDerivedType(tag: DW_TAG_inheritance, scope: !699, baseType: !218, extraData: i32 0)
!703 = !DIDerivedType(tag: DW_TAG_inheritance, scope: !699, baseType: !347, extraData: i32 0)
!704 = !DIDerivedType(tag: DW_TAG_member, name: "rawptr", scope: !699, file: !269, line: 1, baseType: !705, size: 64, align: 8)
!705 = !DIDerivedType(tag: DW_TAG_pointer_type, baseType: !706, size: 64, dwarfAddressSpace: 0)
!706 = !DIDerivedType(tag: DW_TAG_const_type, baseType: !707)
!707 = distinct !DICompositeType(tag: DW_TAG_structure_type, name: "RawArray<UInt8>", file: !100, size: 136, elements: !708, identifier: "RawArray<UInt8> @local?")
!708 = !{!709, !710, !711}
!709 = !DIDerivedType(tag: DW_TAG_member, name: "$ti", scope: !707, file: !100, baseType: !369, size: 64, flags: DIFlagArtificial)
!710 = !DIDerivedType(tag: DW_TAG_member, name: "size", scope: !707, file: !100, baseType: !691, size: 64, offset: 64)
!711 = !DIDerivedType(tag: DW_TAG_member, name: "elements", scope: !707, file: !100, baseType: !153, size: 8, align: 8, offset: 128)
!712 = !DIDerivedType(tag: DW_TAG_member, name: "start", scope: !699, file: !269, line: 1, baseType: !407, size: 64, align: 8, offset: 64)
!713 = !DIDerivedType(tag: DW_TAG_member, name: "len", scope: !699, file: !269, line: 1, baseType: !407, size: 64, align: 8, offset: 128)
!714 = !DISubprogram(name: "toArray", linkageName: "_CNat10CollectionIG_E7toArrayHWLEv", scope: !229, file: !228, type: !715, flags: DIFlagPrototyped, spFlags: 0)
!715 = !DISubroutineType(types: !716)
!716 = !{!717, !261}
!717 = distinct !DICompositeType(tag: DW_TAG_structure_type, name: "Array<UInt8>", scope: !193, file: !269, line: 81, size: 192, align: 8, elements: !718, identifier: "$0_Struct-_CNat5ArrayIG_E<UInt8> @local!")
!718 = !{!719, !720, !721, !722, !730, !731}
!719 = !DIDerivedType(tag: DW_TAG_inheritance, scope: !717, baseType: !272, extraData: i32 0)
!720 = !DIDerivedType(tag: DW_TAG_inheritance, scope: !717, baseType: !218, extraData: i32 0)
!721 = !DIDerivedType(tag: DW_TAG_inheritance, scope: !717, baseType: !347, extraData: i32 0)
!722 = !DIDerivedType(tag: DW_TAG_member, name: "rawptr", scope: !717, file: !269, line: 1, baseType: !723, size: 64, align: 8)
!723 = !DIDerivedType(tag: DW_TAG_pointer_type, baseType: !724, size: 64, dwarfAddressSpace: 0)
!724 = !DIDerivedType(tag: DW_TAG_const_type, baseType: !725)
!725 = distinct !DICompositeType(tag: DW_TAG_structure_type, name: "RawArray<UInt8>", file: !100, size: 136, elements: !726, identifier: "RawArray<UInt8> @local!")
!726 = !{!727, !728, !729}
!727 = !DIDerivedType(tag: DW_TAG_member, name: "$ti", scope: !725, file: !100, baseType: !369, size: 64, flags: DIFlagArtificial)
!728 = !DIDerivedType(tag: DW_TAG_member, name: "size", scope: !725, file: !100, baseType: !691, size: 64, offset: 64)
!729 = !DIDerivedType(tag: DW_TAG_member, name: "elements", scope: !725, file: !100, baseType: !153, size: 8, align: 8, offset: 128)
!730 = !DIDerivedType(tag: DW_TAG_member, name: "start", scope: !717, file: !269, line: 1, baseType: !388, size: 64, align: 8, offset: 64)
!731 = !DIDerivedType(tag: DW_TAG_member, name: "len", scope: !717, file: !269, line: 1, baseType: !388, size: 64, align: 8, offset: 128)
!732 = !DIDerivedType(tag: DW_TAG_inheritance, scope: !223, baseType: !733, extraData: i32 0)
!733 = !DIDerivedType(tag: DW_TAG_typedef, name: "Comparable<std.core::String>", file: !110, baseType: !734)
!734 = distinct !DICompositeType(tag: DW_TAG_class_type, name: "Interface$Comparable<std.core::String>", scope: !193, file: !110, line: 229, size: 64, flags: DIFlagTypePassByReference, elements: !735, identifier: "Class-_CNat10ComparableIG_E<Struct-_CNat6StringE>")
!735 = !{!736, !812, !820, !828, !836, !844, !964, !967, !968, !969, !970, !971, !974, !977, !978, !979, !980}
!736 = !DIDerivedType(tag: DW_TAG_inheritance, scope: !734, baseType: !737, extraData: i32 0)
!737 = !DIDerivedType(tag: DW_TAG_typedef, name: "Equatable<std.core::String>", file: !199, baseType: !738)
!738 = distinct !DICompositeType(tag: DW_TAG_class_type, name: "Interface$Equatable<std.core::String>", scope: !193, file: !199, line: 39, size: 64, flags: DIFlagTypePassByReference, elements: !739, identifier: "Class-_CNat9EquatableIG_E<Struct-_CNat6StringE>")
!739 = !{!740, !788, !802, !806, !809}
!740 = !DIDerivedType(tag: DW_TAG_inheritance, scope: !738, baseType: !741, extraData: i32 0)
!741 = !DIDerivedType(tag: DW_TAG_typedef, name: "Equal<std.core::String>", file: !199, baseType: !742)
!742 = distinct !DICompositeType(tag: DW_TAG_class_type, name: "Interface$Equal<std.core::String>", scope: !193, file: !199, line: 11, size: 64, flags: DIFlagTypePassByReference, elements: !743, identifier: "Class-_CNat5EqualIG_E<Struct-_CNat6StringE>")
!743 = !{!744, !748, !773}
!744 = !DISubprogram(name: "==", linkageName: "_CNat5EqualIG_EeqHG_", scope: !742, file: !199, type: !745, virtualIndex: 0, flags: DIFlagPrototyped, spFlags: DISPFlagPureVirtual)
!745 = !DISubroutineType(types: !746)
!746 = !{!209, !747, !223}
!747 = !DIDerivedType(tag: DW_TAG_ptr_to_member_type, baseType: !742, align: 64, flags: DIFlagArtificial | DIFlagObjectPointer, extraData: !742)
!748 = !DISubprogram(name: "==", linkageName: "_CNat5EqualIG_EeqHWLEG_QLE", scope: !742, file: !199, type: !749, flags: DIFlagPrototyped, spFlags: 0)
!749 = !DISubroutineType(types: !750)
!750 = !{!209, !747, !751}
!751 = distinct !DICompositeType(tag: DW_TAG_structure_type, name: "String", scope: !193, file: !224, line: 32, size: 128, align: 8, elements: !752, identifier: "$0_Struct-_CNat6StringE @local!")
!752 = !{!753, !754, !755, !766, !767, !768, !772}
!753 = !DIDerivedType(tag: DW_TAG_inheritance, scope: !751, baseType: !227, extraData: i32 0)
!754 = !DIDerivedType(tag: DW_TAG_inheritance, scope: !751, baseType: !734, extraData: i32 0)
!755 = !DIDerivedType(tag: DW_TAG_inheritance, scope: !751, baseType: !756, extraData: i32 0)
!756 = !DIDerivedType(tag: DW_TAG_typedef, name: "Hashable", file: !757, baseType: !758)
!757 = !DIFile(filename: "hashable.cj", directory: "std.core")
!758 = distinct !DICompositeType(tag: DW_TAG_class_type, name: "Interface$Hashable", scope: !193, file: !757, line: 11, size: 64, flags: DIFlagTypePassByReference, elements: !759, identifier: "Class-_CNat8HashableE")
!759 = !{!760, !764, !765}
!760 = !DISubprogram(name: "hashCode", linkageName: "_CNat8Hashable8hashCodeHv", scope: !758, file: !757, type: !761, virtualIndex: 0, flags: DIFlagPrototyped, spFlags: DISPFlagPureVirtual)
!761 = !DISubroutineType(types: !762)
!762 = !{!172, !763}
!763 = !DIDerivedType(tag: DW_TAG_ptr_to_member_type, baseType: !758, align: 64, flags: DIFlagArtificial | DIFlagObjectPointer, extraData: !758)
!764 = !DISubprogram(name: "hashCode", linkageName: "_CNat8Hashable8hashCodeHWlEv", scope: !758, file: !757, type: !761, flags: DIFlagPrototyped, spFlags: 0)
!765 = !DISubprogram(name: "hashCode", linkageName: "_CNat8Hashable8hashCodeHWLEv", scope: !758, file: !757, type: !761, flags: DIFlagPrototyped, spFlags: 0)
!766 = !DIDerivedType(tag: DW_TAG_inheritance, scope: !751, baseType: !218, extraData: i32 0)
!767 = !DIDerivedType(tag: DW_TAG_member, name: "myData", scope: !751, file: !224, line: 1, baseType: !723, size: 64, align: 8)
!768 = !DIDerivedType(tag: DW_TAG_member, name: "start", scope: !751, file: !224, line: 1, baseType: !769, size: 32, align: 8, offset: 64)
!769 = !DIDerivedType(tag: DW_TAG_const_type, baseType: !770)
!770 = !DIDerivedType(tag: DW_TAG_typedef, name: "UInt32 @local!", file: !100, baseType: !771)
!771 = !DIBasicType(name: "UInt32 @local!", size: 32, encoding: DW_ATE_unsigned)
!772 = !DIDerivedType(tag: DW_TAG_member, name: "length", scope: !751, file: !224, line: 1, baseType: !769, size: 32, align: 8, offset: 96)
!773 = !DISubprogram(name: "==", linkageName: "_CNat5EqualIG_EeqHWlEG_QlE", scope: !742, file: !199, type: !774, flags: DIFlagPrototyped, spFlags: 0)
!774 = !DISubroutineType(types: !775)
!775 = !{!209, !747, !776}
!776 = distinct !DICompositeType(tag: DW_TAG_structure_type, name: "String", scope: !193, file: !224, line: 32, size: 128, align: 8, elements: !777, identifier: "$0_Struct-_CNat6StringE @local?")
!777 = !{!778, !779, !780, !781, !782, !783, !787}
!778 = !DIDerivedType(tag: DW_TAG_inheritance, scope: !776, baseType: !227, extraData: i32 0)
!779 = !DIDerivedType(tag: DW_TAG_inheritance, scope: !776, baseType: !734, extraData: i32 0)
!780 = !DIDerivedType(tag: DW_TAG_inheritance, scope: !776, baseType: !756, extraData: i32 0)
!781 = !DIDerivedType(tag: DW_TAG_inheritance, scope: !776, baseType: !218, extraData: i32 0)
!782 = !DIDerivedType(tag: DW_TAG_member, name: "myData", scope: !776, file: !224, line: 1, baseType: !705, size: 64, align: 8)
!783 = !DIDerivedType(tag: DW_TAG_member, name: "start", scope: !776, file: !224, line: 1, baseType: !784, size: 32, align: 8, offset: 64)
!784 = !DIDerivedType(tag: DW_TAG_const_type, baseType: !785)
!785 = !DIDerivedType(tag: DW_TAG_typedef, name: "UInt32 @local?", file: !100, baseType: !786)
!786 = !DIBasicType(name: "UInt32 @local?", size: 32, encoding: DW_ATE_unsigned)
!787 = !DIDerivedType(tag: DW_TAG_member, name: "length", scope: !776, file: !224, line: 1, baseType: !784, size: 32, align: 8, offset: 96)
!788 = !DIDerivedType(tag: DW_TAG_inheritance, scope: !738, baseType: !789, extraData: i32 0)
!789 = !DIDerivedType(tag: DW_TAG_typedef, name: "NotEqual<std.core::String>", file: !199, baseType: !790)
!790 = distinct !DICompositeType(tag: DW_TAG_class_type, name: "Interface$NotEqual<std.core::String>", scope: !193, file: !199, line: 25, size: 64, flags: DIFlagTypePassByReference, elements: !791, identifier: "Class-_CNat8NotEqualIG_E<Struct-_CNat6StringE>")
!791 = !{!792, !796, !799}
!792 = !DISubprogram(name: "!=", linkageName: "_CNat8NotEqualIG_EneHG_", scope: !790, file: !199, type: !793, virtualIndex: 0, flags: DIFlagPrototyped, spFlags: DISPFlagPureVirtual)
!793 = !DISubroutineType(types: !794)
!794 = !{!209, !795, !223}
!795 = !DIDerivedType(tag: DW_TAG_ptr_to_member_type, baseType: !790, align: 64, flags: DIFlagArtificial | DIFlagObjectPointer, extraData: !790)
!796 = !DISubprogram(name: "!=", linkageName: "_CNat8NotEqualIG_EneHWLEG_QLE", scope: !790, file: !199, type: !797, flags: DIFlagPrototyped, spFlags: 0)
!797 = !DISubroutineType(types: !798)
!798 = !{!209, !795, !751}
!799 = !DISubprogram(name: "!=", linkageName: "_CNat8NotEqualIG_EneHWlEG_QlE", scope: !790, file: !199, type: !800, flags: DIFlagPrototyped, spFlags: 0)
!800 = !DISubroutineType(types: !801)
!801 = !{!209, !795, !776}
!802 = !DISubprogram(name: "!=", linkageName: "_CNat9EquatableIG_EneHG_", scope: !738, file: !199, type: !803, flags: DIFlagPrototyped, spFlags: 0)
!803 = !DISubroutineType(types: !804)
!804 = !{!209, !805, !223}
!805 = !DIDerivedType(tag: DW_TAG_ptr_to_member_type, baseType: !738, align: 64, flags: DIFlagArtificial | DIFlagObjectPointer, extraData: !738)
!806 = !DISubprogram(name: "!=", linkageName: "_CNat9EquatableIG_EneHWLEG_QLE", scope: !738, file: !199, type: !807, flags: DIFlagPrototyped, spFlags: 0)
!807 = !DISubroutineType(types: !808)
!808 = !{!209, !805, !751}
!809 = !DISubprogram(name: "!=", linkageName: "_CNat9EquatableIG_EneHWlEG_QlE", scope: !738, file: !199, type: !810, flags: DIFlagPrototyped, spFlags: 0)
!810 = !DISubroutineType(types: !811)
!811 = !{!209, !805, !776}
!812 = !DIDerivedType(tag: DW_TAG_inheritance, scope: !734, baseType: !813, extraData: i32 0)
!813 = !DIDerivedType(tag: DW_TAG_typedef, name: "Greater<std.core::String>", file: !110, baseType: !814)
!814 = distinct !DICompositeType(tag: DW_TAG_class_type, name: "Interface$Greater<std.core::String>", scope: !193, file: !110, line: 217, size: 64, flags: DIFlagTypePassByReference, elements: !815, identifier: "Class-_CNat7GreaterIG_E<Struct-_CNat6StringE>")
!815 = !{!816}
!816 = !DISubprogram(name: ">", linkageName: "_CNat7GreaterIG_EgtHG_", scope: !814, file: !110, type: !817, virtualIndex: 0, flags: DIFlagPrototyped, spFlags: DISPFlagPureVirtual)
!817 = !DISubroutineType(types: !818)
!818 = !{!209, !819, !223}
!819 = !DIDerivedType(tag: DW_TAG_ptr_to_member_type, baseType: !814, align: 64, flags: DIFlagArtificial | DIFlagObjectPointer, extraData: !814)
!820 = !DIDerivedType(tag: DW_TAG_inheritance, scope: !734, baseType: !821, extraData: i32 0)
!821 = !DIDerivedType(tag: DW_TAG_typedef, name: "GreaterOrEqual<std.core::String>", file: !110, baseType: !822)
!822 = distinct !DICompositeType(tag: DW_TAG_class_type, name: "Interface$GreaterOrEqual<std.core::String>", scope: !193, file: !110, line: 225, size: 64, flags: DIFlagTypePassByReference, elements: !823, identifier: "Class-_CNat14GreaterOrEqualIG_E<Struct-_CNat6StringE>")
!823 = !{!824}
!824 = !DISubprogram(name: ">=", linkageName: "_CNat14GreaterOrEqualIG_EgeHG_", scope: !822, file: !110, type: !825, virtualIndex: 0, flags: DIFlagPrototyped, spFlags: DISPFlagPureVirtual)
!825 = !DISubroutineType(types: !826)
!826 = !{!209, !827, !223}
!827 = !DIDerivedType(tag: DW_TAG_ptr_to_member_type, baseType: !822, align: 64, flags: DIFlagArtificial | DIFlagObjectPointer, extraData: !822)
!828 = !DIDerivedType(tag: DW_TAG_inheritance, scope: !734, baseType: !829, extraData: i32 0)
!829 = !DIDerivedType(tag: DW_TAG_typedef, name: "Less<std.core::String>", file: !110, baseType: !830)
!830 = distinct !DICompositeType(tag: DW_TAG_class_type, name: "Interface$Less<std.core::String>", scope: !193, file: !110, line: 213, size: 64, flags: DIFlagTypePassByReference, elements: !831, identifier: "Class-_CNat4LessIG_E<Struct-_CNat6StringE>")
!831 = !{!832}
!832 = !DISubprogram(name: "<", linkageName: "_CNat4LessIG_EltHG_", scope: !830, file: !110, type: !833, virtualIndex: 0, flags: DIFlagPrototyped, spFlags: DISPFlagPureVirtual)
!833 = !DISubroutineType(types: !834)
!834 = !{!209, !835, !223}
!835 = !DIDerivedType(tag: DW_TAG_ptr_to_member_type, baseType: !830, align: 64, flags: DIFlagArtificial | DIFlagObjectPointer, extraData: !830)
!836 = !DIDerivedType(tag: DW_TAG_inheritance, scope: !734, baseType: !837, extraData: i32 0)
!837 = !DIDerivedType(tag: DW_TAG_typedef, name: "LessOrEqual<std.core::String>", file: !110, baseType: !838)
!838 = distinct !DICompositeType(tag: DW_TAG_class_type, name: "Interface$LessOrEqual<std.core::String>", scope: !193, file: !110, line: 221, size: 64, flags: DIFlagTypePassByReference, elements: !839, identifier: "Class-_CNat11LessOrEqualIG_E<Struct-_CNat6StringE>")
!839 = !{!840}
!840 = !DISubprogram(name: "<=", linkageName: "_CNat11LessOrEqualIG_EleHG_", scope: !838, file: !110, type: !841, virtualIndex: 0, flags: DIFlagPrototyped, spFlags: DISPFlagPureVirtual)
!841 = !DISubroutineType(types: !842)
!842 = !{!209, !843, !223}
!843 = !DIDerivedType(tag: DW_TAG_ptr_to_member_type, baseType: !838, align: 64, flags: DIFlagArtificial | DIFlagObjectPointer, extraData: !838)
!844 = !DISubprogram(name: "compare", linkageName: "_CNat10ComparableIG_E7compareHG_", scope: !734, file: !110, type: !845, virtualIndex: 0, flags: DIFlagPrototyped, spFlags: DISPFlagPureVirtual)
!845 = !DISubroutineType(types: !846)
!846 = !{!847, !963, !223}
!847 = distinct !DICompositeType(tag: DW_TAG_structure_type, name: "E0$Ordering", scope: !193, file: !110, line: 209, size: 32, elements: !848, identifier: "$Enum-_CNat8OrderingE")
!848 = !{!849, !850, !851, !962}
!849 = !DIDerivedType(tag: DW_TAG_member, name: "constructor", scope: !847, file: !110, baseType: !109, size: 32)
!850 = !DIDerivedType(tag: DW_TAG_inheritance, scope: !847, baseType: !218, extraData: i32 0)
!851 = !DIDerivedType(tag: DW_TAG_inheritance, scope: !847, baseType: !852, extraData: i32 0)
!852 = !DIDerivedType(tag: DW_TAG_typedef, name: "Comparable<std.core::Ordering>", file: !110, baseType: !853)
!853 = distinct !DICompositeType(tag: DW_TAG_class_type, name: "Interface$Comparable<std.core::Ordering>", scope: !193, file: !110, line: 229, size: 64, flags: DIFlagTypePassByReference, elements: !854, identifier: "Class-_CNat10ComparableIG_E<Enum-_CNat8OrderingE>")
!854 = !{!855, !909, !917, !925, !933, !941, !945, !948, !949, !950, !951, !952, !955, !958, !959, !960, !961}
!855 = !DIDerivedType(tag: DW_TAG_inheritance, scope: !853, baseType: !856, extraData: i32 0)
!856 = !DIDerivedType(tag: DW_TAG_typedef, name: "Equatable<std.core::Ordering>", file: !199, baseType: !857)
!857 = distinct !DICompositeType(tag: DW_TAG_class_type, name: "Interface$Equatable<std.core::Ordering>", scope: !193, file: !199, line: 39, size: 64, flags: DIFlagTypePassByReference, elements: !858, identifier: "Class-_CNat9EquatableIG_E<Enum-_CNat8OrderingE>")
!858 = !{!859, !885, !899, !903, !906}
!859 = !DIDerivedType(tag: DW_TAG_inheritance, scope: !857, baseType: !860, extraData: i32 0)
!860 = !DIDerivedType(tag: DW_TAG_typedef, name: "Equal<std.core::Ordering>", file: !199, baseType: !861)
!861 = distinct !DICompositeType(tag: DW_TAG_class_type, name: "Interface$Equal<std.core::Ordering>", scope: !193, file: !199, line: 11, size: 64, flags: DIFlagTypePassByReference, elements: !862, identifier: "Class-_CNat5EqualIG_E<Enum-_CNat8OrderingE>")
!862 = !{!863, !867, !876}
!863 = !DISubprogram(name: "==", linkageName: "_CNat5EqualIG_EeqHG_", scope: !861, file: !199, type: !864, virtualIndex: 0, flags: DIFlagPrototyped, spFlags: DISPFlagPureVirtual)
!864 = !DISubroutineType(types: !865)
!865 = !{!209, !866, !847}
!866 = !DIDerivedType(tag: DW_TAG_ptr_to_member_type, baseType: !861, align: 64, flags: DIFlagArtificial | DIFlagObjectPointer, extraData: !861)
!867 = !DISubprogram(name: "==", linkageName: "_CNat5EqualIG_EeqHWLEG_QLE", scope: !861, file: !199, type: !868, flags: DIFlagPrototyped, spFlags: 0)
!868 = !DISubroutineType(types: !869)
!869 = !{!209, !866, !870}
!870 = distinct !DICompositeType(tag: DW_TAG_structure_type, name: "E0$Ordering", scope: !193, file: !110, line: 209, size: 32, elements: !871, identifier: "$Enum-_CNat8OrderingE @local!")
!871 = !{!872, !873, !874, !875}
!872 = !DIDerivedType(tag: DW_TAG_member, name: "constructor", scope: !870, file: !110, baseType: !116, size: 32)
!873 = !DIDerivedType(tag: DW_TAG_inheritance, scope: !870, baseType: !218, extraData: i32 0)
!874 = !DIDerivedType(tag: DW_TAG_inheritance, scope: !870, baseType: !853, extraData: i32 0)
!875 = !DIDerivedType(tag: DW_TAG_inheritance, scope: !870, baseType: !756, extraData: i32 0)
!876 = !DISubprogram(name: "==", linkageName: "_CNat5EqualIG_EeqHWlEG_QlE", scope: !861, file: !199, type: !877, flags: DIFlagPrototyped, spFlags: 0)
!877 = !DISubroutineType(types: !878)
!878 = !{!209, !866, !879}
!879 = distinct !DICompositeType(tag: DW_TAG_structure_type, name: "E0$Ordering", scope: !193, file: !110, line: 209, size: 32, elements: !880, identifier: "$Enum-_CNat8OrderingE @local?")
!880 = !{!881, !882, !883, !884}
!881 = !DIDerivedType(tag: DW_TAG_member, name: "constructor", scope: !879, file: !110, baseType: !117, size: 32)
!882 = !DIDerivedType(tag: DW_TAG_inheritance, scope: !879, baseType: !218, extraData: i32 0)
!883 = !DIDerivedType(tag: DW_TAG_inheritance, scope: !879, baseType: !853, extraData: i32 0)
!884 = !DIDerivedType(tag: DW_TAG_inheritance, scope: !879, baseType: !756, extraData: i32 0)
!885 = !DIDerivedType(tag: DW_TAG_inheritance, scope: !857, baseType: !886, extraData: i32 0)
!886 = !DIDerivedType(tag: DW_TAG_typedef, name: "NotEqual<std.core::Ordering>", file: !199, baseType: !887)
!887 = distinct !DICompositeType(tag: DW_TAG_class_type, name: "Interface$NotEqual<std.core::Ordering>", scope: !193, file: !199, line: 25, size: 64, flags: DIFlagTypePassByReference, elements: !888, identifier: "Class-_CNat8NotEqualIG_E<Enum-_CNat8OrderingE>")
!888 = !{!889, !893, !896}
!889 = !DISubprogram(name: "!=", linkageName: "_CNat8NotEqualIG_EneHG_", scope: !887, file: !199, type: !890, virtualIndex: 0, flags: DIFlagPrototyped, spFlags: DISPFlagPureVirtual)
!890 = !DISubroutineType(types: !891)
!891 = !{!209, !892, !847}
!892 = !DIDerivedType(tag: DW_TAG_ptr_to_member_type, baseType: !887, align: 64, flags: DIFlagArtificial | DIFlagObjectPointer, extraData: !887)
!893 = !DISubprogram(name: "!=", linkageName: "_CNat8NotEqualIG_EneHWLEG_QLE", scope: !887, file: !199, type: !894, flags: DIFlagPrototyped, spFlags: 0)
!894 = !DISubroutineType(types: !895)
!895 = !{!209, !892, !870}
!896 = !DISubprogram(name: "!=", linkageName: "_CNat8NotEqualIG_EneHWlEG_QlE", scope: !887, file: !199, type: !897, flags: DIFlagPrototyped, spFlags: 0)
!897 = !DISubroutineType(types: !898)
!898 = !{!209, !892, !879}
!899 = !DISubprogram(name: "!=", linkageName: "_CNat9EquatableIG_EneHG_", scope: !857, file: !199, type: !900, flags: DIFlagPrototyped, spFlags: 0)
!900 = !DISubroutineType(types: !901)
!901 = !{!209, !902, !847}
!902 = !DIDerivedType(tag: DW_TAG_ptr_to_member_type, baseType: !857, align: 64, flags: DIFlagArtificial | DIFlagObjectPointer, extraData: !857)
!903 = !DISubprogram(name: "!=", linkageName: "_CNat9EquatableIG_EneHWLEG_QLE", scope: !857, file: !199, type: !904, flags: DIFlagPrototyped, spFlags: 0)
!904 = !DISubroutineType(types: !905)
!905 = !{!209, !902, !870}
!906 = !DISubprogram(name: "!=", linkageName: "_CNat9EquatableIG_EneHWlEG_QlE", scope: !857, file: !199, type: !907, flags: DIFlagPrototyped, spFlags: 0)
!907 = !DISubroutineType(types: !908)
!908 = !{!209, !902, !879}
!909 = !DIDerivedType(tag: DW_TAG_inheritance, scope: !853, baseType: !910, extraData: i32 0)
!910 = !DIDerivedType(tag: DW_TAG_typedef, name: "Greater<std.core::Ordering>", file: !110, baseType: !911)
!911 = distinct !DICompositeType(tag: DW_TAG_class_type, name: "Interface$Greater<std.core::Ordering>", scope: !193, file: !110, line: 217, size: 64, flags: DIFlagTypePassByReference, elements: !912, identifier: "Class-_CNat7GreaterIG_E<Enum-_CNat8OrderingE>")
!912 = !{!913}
!913 = !DISubprogram(name: ">", linkageName: "_CNat7GreaterIG_EgtHG_", scope: !911, file: !110, type: !914, virtualIndex: 0, flags: DIFlagPrototyped, spFlags: DISPFlagPureVirtual)
!914 = !DISubroutineType(types: !915)
!915 = !{!209, !916, !847}
!916 = !DIDerivedType(tag: DW_TAG_ptr_to_member_type, baseType: !911, align: 64, flags: DIFlagArtificial | DIFlagObjectPointer, extraData: !911)
!917 = !DIDerivedType(tag: DW_TAG_inheritance, scope: !853, baseType: !918, extraData: i32 0)
!918 = !DIDerivedType(tag: DW_TAG_typedef, name: "GreaterOrEqual<std.core::Ordering>", file: !110, baseType: !919)
!919 = distinct !DICompositeType(tag: DW_TAG_class_type, name: "Interface$GreaterOrEqual<std.core::Ordering>", scope: !193, file: !110, line: 225, size: 64, flags: DIFlagTypePassByReference, elements: !920, identifier: "Class-_CNat14GreaterOrEqualIG_E<Enum-_CNat8OrderingE>")
!920 = !{!921}
!921 = !DISubprogram(name: ">=", linkageName: "_CNat14GreaterOrEqualIG_EgeHG_", scope: !919, file: !110, type: !922, virtualIndex: 0, flags: DIFlagPrototyped, spFlags: DISPFlagPureVirtual)
!922 = !DISubroutineType(types: !923)
!923 = !{!209, !924, !847}
!924 = !DIDerivedType(tag: DW_TAG_ptr_to_member_type, baseType: !919, align: 64, flags: DIFlagArtificial | DIFlagObjectPointer, extraData: !919)
!925 = !DIDerivedType(tag: DW_TAG_inheritance, scope: !853, baseType: !926, extraData: i32 0)
!926 = !DIDerivedType(tag: DW_TAG_typedef, name: "Less<std.core::Ordering>", file: !110, baseType: !927)
!927 = distinct !DICompositeType(tag: DW_TAG_class_type, name: "Interface$Less<std.core::Ordering>", scope: !193, file: !110, line: 213, size: 64, flags: DIFlagTypePassByReference, elements: !928, identifier: "Class-_CNat4LessIG_E<Enum-_CNat8OrderingE>")
!928 = !{!929}
!929 = !DISubprogram(name: "<", linkageName: "_CNat4LessIG_EltHG_", scope: !927, file: !110, type: !930, virtualIndex: 0, flags: DIFlagPrototyped, spFlags: DISPFlagPureVirtual)
!930 = !DISubroutineType(types: !931)
!931 = !{!209, !932, !847}
!932 = !DIDerivedType(tag: DW_TAG_ptr_to_member_type, baseType: !927, align: 64, flags: DIFlagArtificial | DIFlagObjectPointer, extraData: !927)
!933 = !DIDerivedType(tag: DW_TAG_inheritance, scope: !853, baseType: !934, extraData: i32 0)
!934 = !DIDerivedType(tag: DW_TAG_typedef, name: "LessOrEqual<std.core::Ordering>", file: !110, baseType: !935)
!935 = distinct !DICompositeType(tag: DW_TAG_class_type, name: "Interface$LessOrEqual<std.core::Ordering>", scope: !193, file: !110, line: 221, size: 64, flags: DIFlagTypePassByReference, elements: !936, identifier: "Class-_CNat11LessOrEqualIG_E<Enum-_CNat8OrderingE>")
!936 = !{!937}
!937 = !DISubprogram(name: "<=", linkageName: "_CNat11LessOrEqualIG_EleHG_", scope: !935, file: !110, type: !938, virtualIndex: 0, flags: DIFlagPrototyped, spFlags: DISPFlagPureVirtual)
!938 = !DISubroutineType(types: !939)
!939 = !{!209, !940, !847}
!940 = !DIDerivedType(tag: DW_TAG_ptr_to_member_type, baseType: !935, align: 64, flags: DIFlagArtificial | DIFlagObjectPointer, extraData: !935)
!941 = !DISubprogram(name: "compare", linkageName: "_CNat10ComparableIG_E7compareHG_", scope: !853, file: !110, type: !942, virtualIndex: 0, flags: DIFlagPrototyped, spFlags: DISPFlagPureVirtual)
!942 = !DISubroutineType(types: !943)
!943 = !{!847, !944, !847}
!944 = !DIDerivedType(tag: DW_TAG_ptr_to_member_type, baseType: !853, align: 64, flags: DIFlagArtificial | DIFlagObjectPointer, extraData: !853)
!945 = !DISubprogram(name: "==", linkageName: "_CNat10ComparableIG_EeqHG_", scope: !853, file: !110, type: !946, flags: DIFlagPrototyped, spFlags: 0)
!946 = !DISubroutineType(types: !947)
!947 = !{!209, !944, !847}
!948 = !DISubprogram(name: "<", linkageName: "_CNat10ComparableIG_EltHG_", scope: !853, file: !110, type: !946, flags: DIFlagPrototyped, spFlags: 0)
!949 = !DISubprogram(name: ">", linkageName: "_CNat10ComparableIG_EgtHG_", scope: !853, file: !110, type: !946, flags: DIFlagPrototyped, spFlags: 0)
!950 = !DISubprogram(name: "<=", linkageName: "_CNat10ComparableIG_EleHG_", scope: !853, file: !110, type: !946, flags: DIFlagPrototyped, spFlags: 0)
!951 = !DISubprogram(name: ">=", linkageName: "_CNat10ComparableIG_EgeHG_", scope: !853, file: !110, type: !946, flags: DIFlagPrototyped, spFlags: 0)
!952 = !DISubprogram(name: "compare", linkageName: "_CNat10ComparableIG_E7compareHWlEG_QlE", scope: !853, file: !110, type: !953, flags: DIFlagPrototyped, spFlags: 0)
!953 = !DISubroutineType(types: !954)
!954 = !{!847, !944, !879}
!955 = !DISubprogram(name: "==", linkageName: "_CNat10ComparableIG_EeqHWlEG_QlE", scope: !853, file: !110, type: !956, flags: DIFlagPrototyped, spFlags: 0)
!956 = !DISubroutineType(types: !957)
!957 = !{!209, !944, !879}
!958 = !DISubprogram(name: "<", linkageName: "_CNat10ComparableIG_EltHWlEG_QlE", scope: !853, file: !110, type: !956, flags: DIFlagPrototyped, spFlags: 0)
!959 = !DISubprogram(name: ">", linkageName: "_CNat10ComparableIG_EgtHWlEG_QlE", scope: !853, file: !110, type: !956, flags: DIFlagPrototyped, spFlags: 0)
!960 = !DISubprogram(name: "<=", linkageName: "_CNat10ComparableIG_EleHWlEG_QlE", scope: !853, file: !110, type: !956, flags: DIFlagPrototyped, spFlags: 0)
!961 = !DISubprogram(name: ">=", linkageName: "_CNat10ComparableIG_EgeHWlEG_QlE", scope: !853, file: !110, type: !956, flags: DIFlagPrototyped, spFlags: 0)
!962 = !DIDerivedType(tag: DW_TAG_inheritance, scope: !847, baseType: !756, extraData: i32 0)
!963 = !DIDerivedType(tag: DW_TAG_ptr_to_member_type, baseType: !734, align: 64, flags: DIFlagArtificial | DIFlagObjectPointer, extraData: !734)
!964 = !DISubprogram(name: "==", linkageName: "_CNat10ComparableIG_EeqHG_", scope: !734, file: !110, type: !965, flags: DIFlagPrototyped, spFlags: 0)
!965 = !DISubroutineType(types: !966)
!966 = !{!209, !963, !223}
!967 = !DISubprogram(name: "<", linkageName: "_CNat10ComparableIG_EltHG_", scope: !734, file: !110, type: !965, flags: DIFlagPrototyped, spFlags: 0)
!968 = !DISubprogram(name: ">", linkageName: "_CNat10ComparableIG_EgtHG_", scope: !734, file: !110, type: !965, flags: DIFlagPrototyped, spFlags: 0)
!969 = !DISubprogram(name: "<=", linkageName: "_CNat10ComparableIG_EleHG_", scope: !734, file: !110, type: !965, flags: DIFlagPrototyped, spFlags: 0)
!970 = !DISubprogram(name: ">=", linkageName: "_CNat10ComparableIG_EgeHG_", scope: !734, file: !110, type: !965, flags: DIFlagPrototyped, spFlags: 0)
!971 = !DISubprogram(name: "compare", linkageName: "_CNat10ComparableIG_E7compareHWlEG_QlE", scope: !734, file: !110, type: !972, flags: DIFlagPrototyped, spFlags: 0)
!972 = !DISubroutineType(types: !973)
!973 = !{!847, !963, !776}
!974 = !DISubprogram(name: "==", linkageName: "_CNat10ComparableIG_EeqHWlEG_QlE", scope: !734, file: !110, type: !975, flags: DIFlagPrototyped, spFlags: 0)
!975 = !DISubroutineType(types: !976)
!976 = !{!209, !963, !776}
!977 = !DISubprogram(name: "<", linkageName: "_CNat10ComparableIG_EltHWlEG_QlE", scope: !734, file: !110, type: !975, flags: DIFlagPrototyped, spFlags: 0)
!978 = !DISubprogram(name: ">", linkageName: "_CNat10ComparableIG_EgtHWlEG_QlE", scope: !734, file: !110, type: !975, flags: DIFlagPrototyped, spFlags: 0)
!979 = !DISubprogram(name: "<=", linkageName: "_CNat10ComparableIG_EleHWlEG_QlE", scope: !734, file: !110, type: !975, flags: DIFlagPrototyped, spFlags: 0)
!980 = !DISubprogram(name: ">=", linkageName: "_CNat10ComparableIG_EgeHWlEG_QlE", scope: !734, file: !110, type: !975, flags: DIFlagPrototyped, spFlags: 0)
!981 = !DIDerivedType(tag: DW_TAG_inheritance, scope: !223, baseType: !756, extraData: i32 0)
!982 = !DIDerivedType(tag: DW_TAG_inheritance, scope: !223, baseType: !218, extraData: i32 0)
!983 = !DIDerivedType(tag: DW_TAG_member, name: "myData", scope: !223, file: !224, line: 1, baseType: !685, size: 64, align: 8)
!984 = !DIDerivedType(tag: DW_TAG_member, name: "start", scope: !223, file: !224, line: 1, baseType: !985, size: 32, align: 8, offset: 64)
!985 = !DIDerivedType(tag: DW_TAG_const_type, baseType: !986)
!986 = !DIDerivedType(tag: DW_TAG_typedef, name: "UInt32", file: !100, baseType: !987)
!987 = !DIBasicType(name: "UInt32", size: 32, encoding: DW_ATE_unsigned)
!988 = !DIDerivedType(tag: DW_TAG_member, name: "length", scope: !223, file: !224, line: 1, baseType: !985, size: 32, align: 8, offset: 96)
!989 = !DIDerivedType(tag: DW_TAG_ptr_to_member_type, baseType: !218, align: 64, flags: DIFlagArtificial | DIFlagObjectPointer, extraData: !218)
!990 = !DISubprogram(name: "toString", linkageName: "_CNat8ToString8toStringHWlEv", scope: !218, file: !217, type: !991, flags: DIFlagPrototyped, spFlags: 0)
!991 = !DISubroutineType(types: !992)
!992 = !{!751, !989}
!993 = !DIDerivedType(tag: DW_TAG_inheritance, scope: !212, baseType: !756, extraData: i32 0)
!994 = !DIDerivedType(tag: DW_TAG_member, name: "constructor", scope: !212, file: !103, baseType: !118, size: 8, offset: 64)
!995 = !DISubprogram(name: "$GetGenericDef", linkageName: "$GetGenericDef", scope: !212, file: !100, type: !996, flags: DIFlagPrototyped, spFlags: 0)
!996 = !DISubroutineType(types: !997)
!997 = !{!998}
!998 = distinct !DICompositeType(tag: DW_TAG_structure_type, name: "E2$Option<$G_T>", scope: !193, file: !103, line: 20, size: 96, elements: !999, identifier: "Enum-_CNat6OptionIG_E<Generic-_CNat6OptionIG_E1TE>")
!999 = !{!1000, !1001, !1002, !1003, !1004}
!1000 = !DIDerivedType(tag: DW_TAG_inheritance, scope: !998, baseType: !200, extraData: i32 0)
!1001 = !DIDerivedType(tag: DW_TAG_inheritance, scope: !998, baseType: !216, extraData: i32 0)
!1002 = !DIDerivedType(tag: DW_TAG_inheritance, scope: !998, baseType: !756, extraData: i32 0)
!1003 = !DIDerivedType(tag: DW_TAG_member, name: "constructor", scope: !998, file: !103, baseType: !119, size: 8, offset: 64)
!1004 = !DISubprogram(name: "$GetGenericDef", linkageName: "$GetGenericDef", scope: !998, file: !100, type: !996, flags: DIFlagPrototyped, spFlags: 0)
!1005 = !DISubprogram(name: "==", linkageName: "_CNat5EqualIG_EeqHWLEG_QLE", scope: !204, file: !199, type: !1006, flags: DIFlagPrototyped, spFlags: 0)
!1006 = !DISubroutineType(types: !1007)
!1007 = !{!209, !211, !1008}
!1008 = distinct !DICompositeType(tag: DW_TAG_structure_type, name: "E2$Option<$G_T>", scope: !193, file: !103, line: 20, size: 96, elements: !1009, identifier: "Enum-_CNat6OptionIG_E<Generic-_CNatXNNat6OptionIG_EUoption$K_1TE> @local!")
!1009 = !{!1010, !1011, !1012, !1013, !1014}
!1010 = !DIDerivedType(tag: DW_TAG_inheritance, scope: !1008, baseType: !200, extraData: i32 0)
!1011 = !DIDerivedType(tag: DW_TAG_inheritance, scope: !1008, baseType: !216, extraData: i32 0)
!1012 = !DIDerivedType(tag: DW_TAG_inheritance, scope: !1008, baseType: !756, extraData: i32 0)
!1013 = !DIDerivedType(tag: DW_TAG_member, name: "constructor", scope: !1008, file: !103, baseType: !120, size: 8, offset: 64)
!1014 = !DISubprogram(name: "$GetGenericDef", linkageName: "$GetGenericDef", scope: !1008, file: !100, type: !996, flags: DIFlagPrototyped, spFlags: 0)
!1015 = !DISubprogram(name: "==", linkageName: "_CNat5EqualIG_EeqHWlEG_QlE", scope: !204, file: !199, type: !1016, flags: DIFlagPrototyped, spFlags: 0)
!1016 = !DISubroutineType(types: !1017)
!1017 = !{!209, !211, !1018}
!1018 = distinct !DICompositeType(tag: DW_TAG_structure_type, name: "E2$Option<$G_T>", scope: !193, file: !103, line: 20, size: 96, elements: !1019, identifier: "Enum-_CNat6OptionIG_E<Generic-_CNatXNNat6OptionIG_EUoption$K_1TE> @local?")
!1019 = !{!1020, !1021, !1022, !1023, !1024}
!1020 = !DIDerivedType(tag: DW_TAG_inheritance, scope: !1018, baseType: !200, extraData: i32 0)
!1021 = !DIDerivedType(tag: DW_TAG_inheritance, scope: !1018, baseType: !216, extraData: i32 0)
!1022 = !DIDerivedType(tag: DW_TAG_inheritance, scope: !1018, baseType: !756, extraData: i32 0)
!1023 = !DIDerivedType(tag: DW_TAG_member, name: "constructor", scope: !1018, file: !103, baseType: !121, size: 8, offset: 64)
!1024 = !DISubprogram(name: "$GetGenericDef", linkageName: "$GetGenericDef", scope: !1018, file: !100, type: !996, flags: DIFlagPrototyped, spFlags: 0)
!1025 = !DISubprogram(name: "$GetGenericDef", linkageName: "$GetGenericDef", scope: !204, file: !100, type: !412, flags: DIFlagPrototyped, spFlags: 0)
!1026 = !DIDerivedType(tag: DW_TAG_inheritance, scope: !200, baseType: !1027, extraData: i32 0)
!1027 = !DIDerivedType(tag: DW_TAG_typedef, name: "NotEqual<std.core::Option<$G_T>>", file: !199, baseType: !1028)
!1028 = distinct !DICompositeType(tag: DW_TAG_class_type, name: "Interface$NotEqual<std.core::Option<$G_T>>", scope: !193, file: !199, line: 25, size: 64, flags: DIFlagTypePassByReference, elements: !1029, identifier: "Class-_CNat8NotEqualIG_E<Enum-_CNat6OptionIG_E<Generic-_CNatXNNat6OptionIG_EUoption$K_1TE>>")
!1029 = !{!1030, !1034, !1037, !1040}
!1030 = !DISubprogram(name: "!=", linkageName: "_CNat8NotEqualIG_EneHG_", scope: !1028, file: !199, type: !1031, virtualIndex: 0, flags: DIFlagPrototyped, spFlags: DISPFlagPureVirtual)
!1031 = !DISubroutineType(types: !1032)
!1032 = !{!209, !1033, !212}
!1033 = !DIDerivedType(tag: DW_TAG_ptr_to_member_type, baseType: !1028, align: 64, flags: DIFlagArtificial | DIFlagObjectPointer, extraData: !1028)
!1034 = !DISubprogram(name: "!=", linkageName: "_CNat8NotEqualIG_EneHWLEG_QLE", scope: !1028, file: !199, type: !1035, flags: DIFlagPrototyped, spFlags: 0)
!1035 = !DISubroutineType(types: !1036)
!1036 = !{!209, !1033, !1008}
!1037 = !DISubprogram(name: "!=", linkageName: "_CNat8NotEqualIG_EneHWlEG_QlE", scope: !1028, file: !199, type: !1038, flags: DIFlagPrototyped, spFlags: 0)
!1038 = !DISubroutineType(types: !1039)
!1039 = !{!209, !1033, !1018}
!1040 = !DISubprogram(name: "$GetGenericDef", linkageName: "$GetGenericDef", scope: !1028, file: !100, type: !454, flags: DIFlagPrototyped, spFlags: 0)
!1041 = !DISubprogram(name: "!=", linkageName: "_CNat9EquatableIG_EneHG_", scope: !200, file: !199, type: !1042, flags: DIFlagPrototyped, spFlags: 0)
!1042 = !DISubroutineType(types: !1043)
!1043 = !{!209, !1044, !212}
!1044 = !DIDerivedType(tag: DW_TAG_ptr_to_member_type, baseType: !200, align: 64, flags: DIFlagArtificial | DIFlagObjectPointer, extraData: !200)
!1045 = !DISubprogram(name: "!=", linkageName: "_CNat9EquatableIG_EneHWLEG_QLE", scope: !200, file: !199, type: !1046, flags: DIFlagPrototyped, spFlags: 0)
!1046 = !DISubroutineType(types: !1047)
!1047 = !{!209, !1044, !1008}
!1048 = !DISubprogram(name: "!=", linkageName: "_CNat9EquatableIG_EneHWlEG_QlE", scope: !200, file: !199, type: !1049, flags: DIFlagPrototyped, spFlags: 0)
!1049 = !DISubroutineType(types: !1050)
!1050 = !{!209, !1044, !1018}
!1051 = !DISubprogram(name: "$GetGenericDef", linkageName: "$GetGenericDef", scope: !200, file: !100, type: !492, flags: DIFlagPrototyped, spFlags: 0)
!1052 = !DIDerivedType(tag: DW_TAG_inheritance, scope: !192, baseType: !216, extraData: i32 0)
!1053 = !DIDerivedType(tag: DW_TAG_inheritance, scope: !192, baseType: !756, extraData: i32 0)
!1054 = !DISubprogram(name: "init", linkageName: "_CN7default4Node6<init>HlNNat6OptionICNY_Y0_EE", scope: !185, file: !124, line: 44, type: !1055, scopeLine: 44, flags: DIFlagPrototyped, spFlags: 0)
!1055 = !DISubroutineType(types: !1056)
!1056 = !{!185, !1057, !172, !192}
!1057 = !DIDerivedType(tag: DW_TAG_ptr_to_member_type, baseType: !185, align: 64, flags: DIFlagArtificial | DIFlagObjectPointer, extraData: !185)
!1058 = !DISubroutineType(types: !1059)
!1059 = !{!185, !185, !172, !192}
!1060 = !{!1061, !1063, !1064}
!1061 = !DILocalVariable(name: "this", arg: 1, scope: !184, file: !136, type: !1062, flags: DIFlagArtificial | DIFlagObjectPointer)
!1062 = !DIDerivedType(tag: DW_TAG_const_type, baseType: !185)
!1063 = !DILocalVariable(name: "v", arg: 2, scope: !184, file: !124, line: 44, type: !371)
!1064 = !DILocalVariable(name: "next", arg: 3, scope: !184, file: !124, line: 44, type: !1065)
!1065 = !DIDerivedType(tag: DW_TAG_const_type, baseType: !192)
!1066 = !DILocation(line: 0, scope: !184)
!1067 = !DILocation(line: 44, column: 10, scope: !184)
!1068 = !DILocation(line: 44, column: 20, scope: !184)
!1069 = !DILocation(line: 0, scope: !184, isImplicitCode: true)
!1070 = !DILocation(line: 44, column: 5, scope: !184)
!1071 = !DILocation(line: 44, column: 35, scope: !184)
!1072 = !DILocation(line: 44, column: 47, scope: !184)
!1073 = !DILocation(line: 44, column: 64, scope: !184)
!1074 = distinct !DISubprogram(name: "deep", linkageName: "_CN7default4deepHl", scope: !104, file: !124, line: 51, type: !1075, scopeLine: 51, flags: DIFlagPrototyped, spFlags: DISPFlagDefinition, unit: !99, retainedNodes: !1077)
!1075 = !DISubroutineType(types: !1076)
!1076 = !{!172, !172}
!1077 = !{!1078}
!1078 = !DILocalVariable(name: "n", arg: 1, scope: !1074, file: !124, line: 51, type: !371)
!1079 = !DILocation(line: 51, column: 11, scope: !1074)
!1080 = !DILocation(line: 0, scope: !1074, isImplicitCode: true)
!1081 = !DILocation(line: 52, column: 9, scope: !1074)
!1082 = !DILocation(line: 52, column: 5, scope: !1074)
!1083 = !DILocation(line: 52, column: 19, scope: !1074)
!1084 = !DILocation(line: 53, column: 21, scope: !1074)
!1085 = !{!"branch_weights", i32 1, i32 2000}
!1086 = !DILocation(line: 53, column: 16, scope: !1074)
!1087 = !DILocation(line: 53, column: 12, scope: !1074)
!1088 = !DILocation(line: 53, column: 5, scope: !1074)
!1089 = !{i32 0, %"record.std.core:String" undef}
!1090 = distinct !DISubprogram(name: "init", linkageName: "_CN7default5Mixed6<init>Hv", scope: !1091, file: !124, line: 2, type: !158, scopeLine: 2, flags: DIFlagPrototyped, spFlags: DISPFlagDefinition, unit: !99, declaration: !1098, retainedNodes: !1099)
!1091 = distinct !DICompositeType(tag: DW_TAG_structure_type, name: "Mixed", scope: !104, file: !124, line: 2, size: 128, align: 8, elements: !1092, identifier: "$0_Struct-_CN7default5MixedE")
!1092 = !{!1093, !1096}
!1093 = !DIDerivedType(tag: DW_TAG_member, name: "a", scope: !1091, file: !124, line: 1, baseType: !1094, size: 64, align: 8)
!1094 = !DIDerivedType(tag: DW_TAG_typedef, name: "Float64", file: !100, baseType: !1095)
!1095 = !DIBasicType(name: "Float64", size: 64, encoding: DW_ATE_float)
!1096 = !DIDerivedType(tag: DW_TAG_member, name: "b", scope: !1091, file: !124, line: 1, baseType: !1097, size: 32, align: 8, offset: 64)
!1097 = !DIDerivedType(tag: DW_TAG_typedef, name: "Int32", file: !100, baseType: !111)
!1098 = !DISubprogram(name: "init", linkageName: "_CN7default5Mixed6<init>Hv", scope: !1091, file: !124, line: 2, type: !158, scopeLine: 2, flags: DIFlagPrototyped, spFlags: 0)
!1099 = !{!1100}
!1100 = !DILocalVariable(name: "this", arg: 1, scope: !1090, file: !136, type: !1101, flags: DIFlagArtificial | DIFlagObjectPointer)
!1101 = !DIDerivedType(tag: DW_TAG_const_type, baseType: !1091)
!1102 = !DILocation(line: 0, scope: !1090, isImplicitCode: true)
!1103 = !DILocation(line: 0, scope: !1090)
!1104 = !DILocation(line: 2, column: 16, scope: !1090)
!1105 = !DILocation(line: 2, column: 38, scope: !1090)
!1106 = !DILocation(line: 2, column: 13, scope: !1090)
!1107 = distinct !DISubprogram(name: "init", linkageName: "_CN7default5MyErr6<init>HRNat6StringE", scope: !1108, file: !124, line: 48, type: !1163, scopeLine: 48, flags: DIFlagPrototyped, spFlags: DISPFlagDefinition, unit: !99, declaration: !1159, retainedNodes: !1165)
!1108 = distinct !DICompositeType(tag: DW_TAG_class_type, name: "MyErr", scope: !104, file: !124, line: 47, size: 512, flags: DIFlagTypePassByReference, elements: !1109, identifier: "Class-_CN7default5MyErrE")
!1109 = !{!1110, !1159}
!1110 = !DIDerivedType(tag: DW_TAG_inheritance, scope: !1108, baseType: !1111, extraData: i32 0)
!1111 = distinct !DICompositeType(tag: DW_TAG_class_type, name: "Exception", scope: !193, file: !1112, line: 56, size: 512, flags: DIFlagTypePassByReference, elements: !1113, identifier: "Class-_CNat9ExceptionE")
!1112 = !DIFile(filename: "exception.cj", directory: "std.core")
!1113 = !{!1114, !1115, !1116, !1117, !1124, !1150}
!1114 = !DIDerivedType(tag: DW_TAG_inheritance, scope: !1111, baseType: !188, extraData: i32 0)
!1115 = !DIDerivedType(tag: DW_TAG_inheritance, scope: !1111, baseType: !216, extraData: i32 0)
!1116 = !DIDerivedType(tag: DW_TAG_member, name: "detailMessage", scope: !1111, file: !1112, line: 57, baseType: !223, size: 128, align: 8, offset: 64)
!1117 = !DIDerivedType(tag: DW_TAG_member, name: "pcArray", scope: !1111, file: !1112, line: 58, baseType: !1118, size: 64, align: 8, offset: 192)
!1118 = !DIDerivedType(tag: DW_TAG_pointer_type, baseType: !1119, size: 64, dwarfAddressSpace: 0)
!1119 = distinct !DICompositeType(tag: DW_TAG_structure_type, name: "RawArray<UInt64>", file: !100, size: 192, elements: !1120, identifier: "RawArray<UInt64>")
!1120 = !{!1121, !1122, !1123}
!1121 = !DIDerivedType(tag: DW_TAG_member, name: "$ti", scope: !1119, file: !100, baseType: !369, size: 64, flags: DIFlagArtificial)
!1122 = !DIDerivedType(tag: DW_TAG_member, name: "size", scope: !1119, file: !100, baseType: !691, size: 64, offset: 64)
!1123 = !DIDerivedType(tag: DW_TAG_member, name: "elements", scope: !1119, file: !100, baseType: !156, size: 64, align: 8, offset: 128)
!1124 = !DIDerivedType(tag: DW_TAG_member, name: "traceElementArray", scope: !1111, file: !1112, line: 59, baseType: !1125, size: 192, align: 8, offset: 256)
!1125 = distinct !DICompositeType(tag: DW_TAG_structure_type, name: "Array<std.core::StackTraceElement>", scope: !193, file: !269, line: 81, size: 192, align: 8, elements: !1126, identifier: "$0_Struct-_CNat5ArrayIG_E<Class-_CNat17StackTraceElementE&>")
!1126 = !{!1127, !1128, !1129, !1130, !1148, !1149}
!1127 = !DIDerivedType(tag: DW_TAG_inheritance, scope: !1125, baseType: !272, extraData: i32 0)
!1128 = !DIDerivedType(tag: DW_TAG_inheritance, scope: !1125, baseType: !216, extraData: i32 0)
!1129 = !DIDerivedType(tag: DW_TAG_inheritance, scope: !1125, baseType: !347, extraData: i32 0)
!1130 = !DIDerivedType(tag: DW_TAG_member, name: "rawptr", scope: !1125, file: !269, line: 1, baseType: !1131, size: 64, align: 8)
!1131 = !DIDerivedType(tag: DW_TAG_pointer_type, baseType: !1132, size: 64, dwarfAddressSpace: 0)
!1132 = !DIDerivedType(tag: DW_TAG_const_type, baseType: !1133)
!1133 = distinct !DICompositeType(tag: DW_TAG_structure_type, name: "RawArray<std.core::StackTraceElement>", file: !100, size: 640, elements: !1134, identifier: "RawArray<Class-_CNat17StackTraceElementE&>")
!1134 = !{!1135, !1136, !1137}
!1135 = !DIDerivedType(tag: DW_TAG_member, name: "$ti", scope: !1133, file: !100, baseType: !369, size: 64, flags: DIFlagArtificial)
!1136 = !DIDerivedType(tag: DW_TAG_member, name: "size", scope: !1133, file: !100, baseType: !691, size: 64, offset: 64)
!1137 = !DIDerivedType(tag: DW_TAG_member, name: "elements", scope: !1133, file: !100, baseType: !1138, size: 64, align: 8, offset: 128)
!1138 = !DIDerivedType(tag: DW_TAG_pointer_type, baseType: !1139, size: 64, dwarfAddressSpace: 0)
!1139 = distinct !DICompositeType(tag: DW_TAG_class_type, name: "StackTraceElement", scope: !193, file: !1140, line: 11, size: 512, flags: DIFlagTypePassByReference, elements: !1141, identifier: "Class-_CNat17StackTraceElementE")
!1140 = !DIFile(filename: "stack_trace_element.cj", directory: "std.core")
!1141 = !{!1142, !1143, !1144, !1145, !1146, !1147}
!1142 = !DIDerivedType(tag: DW_TAG_inheritance, scope: !1139, baseType: !188, extraData: i32 0)
!1143 = !DIDerivedType(tag: DW_TAG_inheritance, scope: !1139, baseType: !216, extraData: i32 0)
!1144 = !DIDerivedType(tag: DW_TAG_member, name: "declaringClass", scope: !1139, file: !1140, line: 12, baseType: !223, size: 128, align: 8, offset: 64)
!1145 = !DIDerivedType(tag: DW_TAG_member, name: "methodName", scope: !1139, file: !1140, line: 13, baseType: !223, size: 128, align: 8, offset: 192)
!1146 = !DIDerivedType(tag: DW_TAG_member, name: "fileName", scope: !1139, file: !1140, line: 14, baseType: !223, size: 128, align: 8, offset: 320)
!1147 = !DIDerivedType(tag: DW_TAG_member, name: "lineNumber", scope: !1139, file: !1140, line: 15, baseType: !172, size: 64, align: 8, offset: 448)
!1148 = !DIDerivedType(tag: DW_TAG_member, name: "start", scope: !1125, file: !269, line: 1, baseType: !371, size: 64, align: 8, offset: 64)
!1149 = !DIDerivedType(tag: DW_TAG_member, name: "len", scope: !1125, file: !269, line: 1, baseType: !371, size: 64, align: 8, offset: 128)
!1150 = !DIDerivedType(tag: DW_TAG_member, name: "innerCause", scope: !1111, file: !1112, line: 60, baseType: !1151, size: 64, align: 8, offset: 448)
!1151 = !DIDerivedType(tag: DW_TAG_pointer_type, baseType: !1152, size: 64, dwarfAddressSpace: 0)
!1152 = distinct !DICompositeType(tag: DW_TAG_structure_type, name: "E2$Option<std.core::Exception>", scope: !193, file: !103, line: 20, size: 512, elements: !1153, identifier: "$0_Enum-_CNat6OptionIG_E<Class-_CNat9ExceptionE&>")
!1153 = !{!1154, !1155, !1156, !1157, !1158}
!1154 = !DIDerivedType(tag: DW_TAG_member, name: "constructor_R", scope: !1152, file: !103, baseType: !122, size: 8, offset: 64)
!1155 = !DIDerivedType(tag: DW_TAG_member, name: "val", scope: !1152, file: !103, baseType: !1111, size: 512)
!1156 = !DIDerivedType(tag: DW_TAG_inheritance, scope: !1152, baseType: !198, extraData: i32 0)
!1157 = !DIDerivedType(tag: DW_TAG_inheritance, scope: !1152, baseType: !216, extraData: i32 0)
!1158 = !DIDerivedType(tag: DW_TAG_inheritance, scope: !1152, baseType: !756, extraData: i32 0)
!1159 = !DISubprogram(name: "init", linkageName: "_CN7default5MyErr6<init>HRNat6StringE", scope: !1108, file: !124, line: 48, type: !1160, scopeLine: 48, flags: DIFlagPrototyped, spFlags: 0)
!1160 = !DISubroutineType(types: !1161)
!1161 = !{!1108, !1162, !223}
!1162 = !DIDerivedType(tag: DW_TAG_ptr_to_member_type, baseType: !1108, align: 64, flags: DIFlagArtificial | DIFlagObjectPointer, extraData: !1108)
!1163 = !DISubroutineType(types: !1164)
!1164 = !{!1108, !1108, !223}
!1165 = !{!1166, !1168}
!1166 = !DILocalVariable(name: "this", arg: 1, scope: !1107, file: !136, type: !1167, flags: DIFlagArtificial | DIFlagObjectPointer)
!1167 = !DIDerivedType(tag: DW_TAG_const_type, baseType: !1108)
!1168 = !DILocalVariable(name: "m", arg: 2, scope: !1107, file: !124, line: 48, type: !1169)
!1169 = !DIDerivedType(tag: DW_TAG_const_type, baseType: !223)
!1170 = !{i32 1, %"record.std.core:String" undef}
!1171 = !DILocation(line: 0, scope: !1107)
!1172 = !DILocation(line: 48, column: 10, scope: !1107)
!1173 = !DILocation(line: 0, scope: !1107, isImplicitCode: true)
!1174 = !DILocation(line: 48, column: 23, scope: !1107)
!1175 = !DILocation(line: 48, column: 32, scope: !1107)
!1176 = distinct !DISubprogram(name: "init", linkageName: "_CN7default5Small6<init>Hv", scope: !1177, file: !124, line: 6, type: !158, scopeLine: 6, flags: DIFlagPrototyped, spFlags: DISPFlagDefinition, unit: !99, declaration: !1182, retainedNodes: !1183)
!1177 = distinct !DICompositeType(tag: DW_TAG_structure_type, name: "Small", scope: !104, file: !124, line: 6, size: 24, align: 1, elements: !1178, identifier: "$0_Struct-_CN7default5SmallE")
!1178 = !{!1179, !1180, !1181}
!1179 = !DIDerivedType(tag: DW_TAG_member, name: "a", scope: !1177, file: !124, line: 1, baseType: !153, size: 8, align: 1)
!1180 = !DIDerivedType(tag: DW_TAG_member, name: "b", scope: !1177, file: !124, line: 1, baseType: !153, size: 8, align: 1, offset: 8)
!1181 = !DIDerivedType(tag: DW_TAG_member, name: "c", scope: !1177, file: !124, line: 1, baseType: !153, size: 8, align: 1, offset: 16)
!1182 = !DISubprogram(name: "init", linkageName: "_CN7default5Small6<init>Hv", scope: !1177, file: !124, line: 6, type: !158, scopeLine: 6, flags: DIFlagPrototyped, spFlags: 0)
!1183 = !{!1184}
!1184 = !DILocalVariable(name: "this", arg: 1, scope: !1176, file: !136, type: !1185, flags: DIFlagArtificial | DIFlagObjectPointer)
!1185 = !DIDerivedType(tag: DW_TAG_const_type, baseType: !1177)
!1186 = !DILocation(line: 0, scope: !1176, isImplicitCode: true)
!1187 = !DILocation(line: 0, scope: !1176)
!1188 = !DILocation(line: 6, column: 16, scope: !1176)
!1189 = !DILocation(line: 6, column: 34, scope: !1176)
!1190 = !DILocation(line: 6, column: 52, scope: !1176)
!1191 = !DILocation(line: 6, column: 13, scope: !1176)
!1192 = distinct !DISubprogram(name: "main", linkageName: "_CN7default6<main>Hv", scope: !104, file: !124, line: 61, type: !1193, scopeLine: 61, flags: DIFlagPrototyped, spFlags: DISPFlagDefinition, unit: !99, retainedNodes: !1195)
!1193 = !DISubroutineType(types: !1194)
!1194 = !{!172}
!1195 = !{!1196, !1197, !1198, !1199, !1216, !1217, !1219}
!1196 = !DILocalVariable(name: "head", scope: !1192, file: !124, line: 63, type: !191)
!1197 = !DILocalVariable(name: "sum", scope: !1192, file: !124, line: 64, type: !172)
!1198 = !DILocalVariable(name: "i", scope: !1192, file: !124, line: 65, type: !371)
!1199 = !DILocalVariable(name: "arr", scope: !1192, file: !124, line: 67, type: !1200)
!1200 = !DIDerivedType(tag: DW_TAG_const_type, baseType: !1201)
!1201 = distinct !DICompositeType(tag: DW_TAG_structure_type, name: "Array<Int64>", scope: !193, file: !269, line: 81, size: 192, align: 8, elements: !1202, identifier: "$0_Struct-_CNat5ArrayIG_E<Int64>")
!1202 = !{!1203, !1204, !1205, !1206, !1214, !1215}
!1203 = !DIDerivedType(tag: DW_TAG_inheritance, scope: !1201, baseType: !272, extraData: i32 0)
!1204 = !DIDerivedType(tag: DW_TAG_inheritance, scope: !1201, baseType: !216, extraData: i32 0)
!1205 = !DIDerivedType(tag: DW_TAG_inheritance, scope: !1201, baseType: !347, extraData: i32 0)
!1206 = !DIDerivedType(tag: DW_TAG_member, name: "rawptr", scope: !1201, file: !269, line: 1, baseType: !1207, size: 64, align: 8)
!1207 = !DIDerivedType(tag: DW_TAG_pointer_type, baseType: !1208, size: 64, dwarfAddressSpace: 0)
!1208 = !DIDerivedType(tag: DW_TAG_const_type, baseType: !1209)
!1209 = distinct !DICompositeType(tag: DW_TAG_structure_type, name: "RawArray<Int64>", file: !100, size: 192, elements: !1210, identifier: "RawArray<Int64>")
!1210 = !{!1211, !1212, !1213}
!1211 = !DIDerivedType(tag: DW_TAG_member, name: "$ti", scope: !1209, file: !100, baseType: !369, size: 64, flags: DIFlagArtificial)
!1212 = !DIDerivedType(tag: DW_TAG_member, name: "size", scope: !1209, file: !100, baseType: !691, size: 64, offset: 64)
!1213 = !DIDerivedType(tag: DW_TAG_member, name: "elements", scope: !1209, file: !100, baseType: !172, size: 64, align: 8, offset: 128)
!1214 = !DIDerivedType(tag: DW_TAG_member, name: "start", scope: !1201, file: !269, line: 1, baseType: !371, size: 64, align: 8, offset: 64)
!1215 = !DIDerivedType(tag: DW_TAG_member, name: "len", scope: !1201, file: !269, line: 1, baseType: !371, size: 64, align: 8, offset: 128)
!1216 = !DILocalVariable(name: "caught", scope: !1192, file: !124, line: 70, type: !172)
!1217 = !DILocalVariable(name: "a", scope: !1192, file: !124, line: 72, type: !1218)
!1218 = !DIDerivedType(tag: DW_TAG_const_type, baseType: !1097)
!1219 = !DILocalVariable(name: "d", scope: !1192, file: !124, line: 73, type: !371)
!1220 = !DILocation(line: 0, scope: !1192, isImplicitCode: true)
!1221 = !DILocation(line: 62, column: 5, scope: !1192)
!1222 = !DILocation(line: 63, column: 5, scope: !1192)
!1223 = !DILocation(line: 64, column: 5, scope: !1192)
!1224 = !DILocation(line: 65, column: 10, scope: !1192)
!1225 = !DILocation(line: 65, column: 18, scope: !1192)
!1226 = !DILocation(line: 65, column: 15, scope: !1192)
!1227 = !DILocation(line: 66, column: 21, scope: !1192)
!1228 = !DILocation(line: 66, column: 24, scope: !1192)
!1229 = !DILocation(line: 66, column: 16, scope: !1192)
!1230 = !DILocation(line: 66, column: 9, scope: !1192)
!1231 = !DILocation(line: 67, column: 9, scope: !1192)
!1232 = !DILocation(line: 67, column: 44, scope: !1192)
!1233 = !DILocation(line: 67, column: 19, scope: !1192)
!1234 = !DILocation(line: 68, column: 16, scope: !1192)
!1235 = !DILocation(line: 68, column: 9, scope: !1192)
!1236 = !DILocation(line: 70, column: 5, scope: !1192)
!1237 = !DILocation(line: 71, column: 5, scope: !1238)
!1238 = distinct !DILexicalBlock(scope: !1192, file: !124, line: 71, column: 5)
!1239 = !DILocation(line: 0, scope: !1238, isImplicitCode: true)
!1240 = !DILocation(line: 71, column: 18, scope: !1238)
!1241 = !DILocation(line: 71, column: 11, scope: !1238)
!1242 = !DILocation(line: 72, column: 5, scope: !1192)
!1243 = !DILocation(line: 72, column: 22, scope: !1192)
!1244 = !DILocation(line: 73, column: 5, scope: !1192)
!1245 = !DILocation(line: 73, column: 13, scope: !1192)
!1246 = !DILocation(line: 74, column: 13, scope: !1192)
!1247 = !DILocation(line: 74, column: 14, scope: !1192)
!1248 = !DILocation(line: 74, column: 22, scope: !1192)
!1249 = !DILocation(line: 74, column: 24, scope: !1192)
!1250 = !DILocation(line: 74, column: 28, scope: !1192)
!1251 = !DILocation(line: 74, column: 36, scope: !1192)
!1252 = !DILocation(line: 74, column: 38, scope: !1192)
!1253 = !DILocation(line: 74, column: 45, scope: !1192)
!1254 = !DILocation(line: 74, column: 50, scope: !1192)
!1255 = !DILocation(line: 74, column: 52, scope: !1192)
!1256 = !DILocation(line: 74, column: 54, scope: !1192)
!1257 = !DILocation(line: 74, column: 60, scope: !1192)
!1258 = !DILocation(line: 74, column: 62, scope: !1192)
!1259 = !DILocation(line: 74, column: 5, scope: !1192)
!1260 = !DILocation(line: 75, column: 5, scope: !1192)
!1261 = !DILocation(line: 71, column: 50, scope: !1262)
!1262 = distinct !DILexicalBlock(scope: !1192, file: !124, line: 71, column: 59)
!1263 = !DILocation(line: 0, scope: !1262, isImplicitCode: true)
!1264 = distinct !DISubprogram(name: "exercise", linkageName: "_CN7default8exerciseHv", scope: !104, file: !124, line: 25, type: !137, scopeLine: 25, flags: DIFlagPrototyped, spFlags: DISPFlagDefinition, unit: !99, retainedNodes: !1265)
!1265 = !{!1266, !1271}
!1266 = !DILocalVariable(name: "x", scope: !1264, file: !124, line: 26, type: !1267)
!1267 = !DIDerivedType(tag: DW_TAG_const_type, baseType: !1268)
!1268 = distinct !DICompositeType(tag: DW_TAG_structure_type, name: "BigAlign", scope: !104, file: !124, line: 8, size: 128, align: 16, elements: !1269, identifier: "$0_Struct-_CN7default8BigAlignE")
!1269 = !{!1270}
!1270 = !DIDerivedType(tag: DW_TAG_member, name: "a", scope: !1268, file: !124, line: 1, baseType: !153, size: 8, align: 16)
!1271 = !DILocalVariable(name: "y", scope: !1264, file: !124, line: 27, type: !1272)
!1272 = !DIDerivedType(tag: DW_TAG_const_type, baseType: !153)
!1273 = !DILocation(line: 0, scope: !1264, isImplicitCode: true)
!1274 = !DILocation(line: 26, column: 5, scope: !1264)
!1275 = !DILocation(line: 26, column: 13, scope: !1264)
!1276 = !{{ [15 x i8] } undef}
!1277 = !DILocation(line: 27, column: 5, scope: !1264)
!1278 = !DILocation(line: 27, column: 34, scope: !1264)
!1279 = !DILocation(line: 27, column: 43, scope: !1264)
!1280 = !DILocation(line: 27, column: 13, scope: !1264)
!1281 = !DILocation(line: 29, column: 18, scope: !1264)
!1282 = !DILocation(line: 29, column: 9, scope: !1264)
!1283 = !DILocation(line: 30, column: 18, scope: !1264)
!1284 = !DILocation(line: 30, column: 9, scope: !1264)
!1285 = !DILocation(line: 31, column: 18, scope: !1264)
!1286 = !DILocation(line: 31, column: 9, scope: !1264)
!1287 = !DILocation(line: 32, column: 20, scope: !1264)
!1288 = !DILocation(line: 32, column: 9, scope: !1264)
!1289 = !DILocation(line: 33, column: 19, scope: !1264)
!1290 = !DILocation(line: 33, column: 9, scope: !1264)
!1291 = !DILocation(line: 34, column: 18, scope: !1264)
!1292 = !DILocation(line: 34, column: 9, scope: !1264)
!1293 = !DILocation(line: 35, column: 9, scope: !1264)
!1294 = !DILocation(line: 36, column: 30, scope: !1264)
!1295 = !DILocation(line: 36, column: 9, scope: !1264)
!1296 = !DILocation(line: 38, column: 1, scope: !1264)
!1297 = !{i32 1, %"record.std.core:Array<T>" undef}
!1298 = distinct !DISubprogram(name: "thrower", linkageName: "_CN7default7throwerHl", scope: !104, file: !124, line: 56, type: !1075, scopeLine: 56, flags: DIFlagPrototyped, spFlags: DISPFlagDefinition, unit: !99, retainedNodes: !1299)
!1299 = !{!1300}
!1300 = !DILocalVariable(name: "x", arg: 1, scope: !1298, file: !124, line: 56, type: !371)
!1301 = !DILocation(line: 56, column: 14, scope: !1298)
!1302 = !DILocation(line: 0, scope: !1298, isImplicitCode: true)
!1303 = !DILocation(line: 57, column: 9, scope: !1298)
!1304 = !DILocation(line: 57, column: 5, scope: !1298)
!1305 = !DILocation(line: 57, column: 30, scope: !1298)
!1306 = !DILocation(line: 57, column: 24, scope: !1298)
!1307 = !DILocation(line: 57, column: 18, scope: !1298)
!1308 = !DILocation(line: 58, column: 5, scope: !1298)
!1309 = !{i32 2, %"record.std.core:String" undef}
!1310 = distinct !DISubprogram(name: "init", linkageName: "_CN7default6Triple6<init>Hv", scope: !1311, file: !124, line: 4, type: !158, scopeLine: 4, flags: DIFlagPrototyped, spFlags: DISPFlagDefinition, unit: !99, declaration: !1316, retainedNodes: !1317)
!1311 = distinct !DICompositeType(tag: DW_TAG_structure_type, name: "Triple", scope: !104, file: !124, line: 4, size: 192, align: 8, elements: !1312, identifier: "$0_Struct-_CN7default6TripleE")
!1312 = !{!1313, !1314, !1315}
!1313 = !DIDerivedType(tag: DW_TAG_member, name: "a", scope: !1311, file: !124, line: 1, baseType: !1094, size: 64, align: 8)
!1314 = !DIDerivedType(tag: DW_TAG_member, name: "b", scope: !1311, file: !124, line: 1, baseType: !1094, size: 64, align: 8, offset: 64)
!1315 = !DIDerivedType(tag: DW_TAG_member, name: "c", scope: !1311, file: !124, line: 1, baseType: !1094, size: 64, align: 8, offset: 128)
!1316 = !DISubprogram(name: "init", linkageName: "_CN7default6Triple6<init>Hv", scope: !1311, file: !124, line: 4, type: !158, scopeLine: 4, flags: DIFlagPrototyped, spFlags: 0)
!1317 = !{!1318}
!1318 = !DILocalVariable(name: "this", arg: 1, scope: !1310, file: !136, type: !1319, flags: DIFlagArtificial | DIFlagObjectPointer)
!1319 = !DIDerivedType(tag: DW_TAG_const_type, baseType: !1311)
!1320 = !DILocation(line: 0, scope: !1310, isImplicitCode: true)
!1321 = !DILocation(line: 0, scope: !1310)
!1322 = !DILocation(line: 4, column: 17, scope: !1310)
!1323 = !DILocation(line: 4, column: 39, scope: !1310)
!1324 = !DILocation(line: 4, column: 61, scope: !1310)
!1325 = !DILocation(line: 4, column: 14, scope: !1310)
!1326 = distinct !DISubprogram(name: "witness", linkageName: "_CN7default7witnessHT1_hmENNY_7PayloadENNY_5MaybeE", scope: !104, file: !124, line: 24, type: !1327, scopeLine: 24, flags: DIFlagPrototyped, spFlags: DISPFlagDefinition, unit: !99, retainedNodes: !1354)
!1327 = !DISubroutineType(types: !1328)
!1328 = !{!153, !1329, !1333, !1350}
!1329 = distinct !DICompositeType(tag: DW_TAG_structure_type, name: "Tuple<UInt8,UInt64>", file: !100, size: 128, elements: !1330, identifier: "$0_Tuple(UInt8,UInt64)")
!1330 = !{!1331, !1332}
!1331 = !DIDerivedType(tag: DW_TAG_member, name: "_0", scope: !1329, file: !100, baseType: !153, size: 8, align: 8)
!1332 = !DIDerivedType(tag: DW_TAG_member, name: "_1", scope: !1329, file: !100, baseType: !156, size: 64, align: 8, offset: 64)
!1333 = distinct !DICompositeType(tag: DW_TAG_structure_type, name: "E3$Payload", scope: !104, file: !124, line: 22, size: 104, elements: !1334, identifier: "$Enum-_CN7default7PayloadE")
!1334 = !{!1335, !1341, !1346}
!1335 = !DIDerivedType(tag: DW_TAG_inheritance, scope: !1333, baseType: !1336, extraData: i32 0)
!1336 = distinct !DICompositeType(tag: DW_TAG_structure_type, name: "Payload_ctor_0", scope: !104, file: !124, size: 104, elements: !1337)
!1337 = !{!1338, !1339, !1340}
!1338 = !DIDerivedType(tag: DW_TAG_member, name: "constructor", scope: !1336, file: !124, baseType: !123, size: 32)
!1339 = !DIDerivedType(tag: DW_TAG_member, name: "arg_1", scope: !1336, file: !124, baseType: !153, size: 8, offset: 32)
!1340 = !DIDerivedType(tag: DW_TAG_member, name: "arg_2", scope: !1336, file: !124, baseType: !172, size: 64, offset: 40)
!1341 = !DIDerivedType(tag: DW_TAG_inheritance, scope: !1333, baseType: !1342, extraData: i32 0)
!1342 = distinct !DICompositeType(tag: DW_TAG_structure_type, name: "Payload_ctor_1", scope: !104, file: !124, size: 64, elements: !1343)
!1343 = !{!1344, !1345}
!1344 = !DIDerivedType(tag: DW_TAG_member, name: "constructor", scope: !1342, file: !124, baseType: !123, size: 32)
!1345 = !DIDerivedType(tag: DW_TAG_member, name: "arg_1", scope: !1342, file: !124, baseType: !986, size: 32, offset: 32)
!1346 = !DIDerivedType(tag: DW_TAG_inheritance, scope: !1333, baseType: !1347, extraData: i32 0)
!1347 = distinct !DICompositeType(tag: DW_TAG_structure_type, name: "Payload_ctor_2", scope: !104, file: !124, size: 32, elements: !1348)
!1348 = !{!1349}
!1349 = !DIDerivedType(tag: DW_TAG_member, name: "constructor", scope: !1347, file: !124, baseType: !123, size: 32)
!1350 = distinct !DICompositeType(tag: DW_TAG_structure_type, name: "E2$Maybe", scope: !104, file: !124, line: 23, size: 128, elements: !1351, identifier: "$0_Enum-_CN7default5MaybeE")
!1351 = !{!1352, !1353}
!1352 = !DIDerivedType(tag: DW_TAG_member, name: "constructor", scope: !1350, file: !124, baseType: !129, size: 1, align: 8)
!1353 = !DIDerivedType(tag: DW_TAG_member, name: "val", scope: !1350, file: !124, baseType: !156, size: 64, align: 8, offset: 64)
!1354 = !{!1355, !1357, !1359}
!1355 = !DILocalVariable(name: "t", arg: 1, scope: !1326, file: !124, line: 24, type: !1356)
!1356 = !DIDerivedType(tag: DW_TAG_const_type, baseType: !1329)
!1357 = !DILocalVariable(name: "p", arg: 2, scope: !1326, file: !124, line: 24, type: !1358)
!1358 = !DIDerivedType(tag: DW_TAG_const_type, baseType: !1333)
!1359 = !DILocalVariable(name: "m", arg: 3, scope: !1326, file: !124, line: 24, type: !1360)
!1360 = !DIDerivedType(tag: DW_TAG_const_type, baseType: !1350)
!1361 = !{i32 0, %"Tuple<UInt8,UInt64>" undef, i32 2, %"enum.default:Maybe" undef}
!1362 = !DILocation(line: 24, column: 14, scope: !1326)
!1363 = !DILocation(line: 24, column: 34, scope: !1326)
!1364 = !DILocation(line: 24, column: 46, scope: !1326)
!1365 = !DILocation(line: 0, scope: !1326, isImplicitCode: true)
!1366 = !DILocation(line: 24, column: 65, scope: !1326)
!1367 = distinct !DISubprogram(name: "init", linkageName: "_CN7default8BigAlign6<init>Hv", scope: !1268, file: !124, line: 8, type: !158, scopeLine: 8, flags: DIFlagPrototyped, spFlags: DISPFlagDefinition, unit: !99, declaration: !1368, retainedNodes: !1369)
!1368 = !DISubprogram(name: "init", linkageName: "_CN7default8BigAlign6<init>Hv", scope: !1268, file: !124, line: 8, type: !158, scopeLine: 8, flags: DIFlagPrototyped, spFlags: 0)
!1369 = !{!1370}
!1370 = !DILocalVariable(name: "this", arg: 1, scope: !1367, file: !136, type: !1267, flags: DIFlagArtificial | DIFlagObjectPointer)
!1371 = !DILocation(line: 0, scope: !1367, isImplicitCode: true)
!1372 = !DILocation(line: 0, scope: !1367)
!1373 = !DILocation(line: 8, column: 19, scope: !1367)
!1374 = !DILocation(line: 8, column: 16, scope: !1367)
!1375 = distinct !DISubprogram(name: "init", linkageName: "_CNat5ArrayIlE6<init>Hv", scope: !1376, file: !269, line: 98, type: !1389, scopeLine: 98, flags: DIFlagPrototyped, spFlags: DISPFlagDefinition, unit: !99, declaration: !1391, retainedNodes: !1392)
!1376 = distinct !DICompositeType(tag: DW_TAG_structure_type, name: "Array<$G_T>", scope: !193, file: !269, line: 81, size: 192, align: 8, elements: !1377, identifier: "$0_Struct-_CNat5ArrayIG_E<Generic-_CNat5ArrayIG_E1TE>")
!1377 = !{!1378, !1379, !1380, !1381, !1387, !1388}
!1378 = !DIDerivedType(tag: DW_TAG_inheritance, scope: !1376, baseType: !272, extraData: i32 0)
!1379 = !DIDerivedType(tag: DW_TAG_inheritance, scope: !1376, baseType: !216, extraData: i32 0)
!1380 = !DIDerivedType(tag: DW_TAG_inheritance, scope: !1376, baseType: !347, extraData: i32 0)
!1381 = !DIDerivedType(tag: DW_TAG_member, name: "rawptr", scope: !1376, file: !269, line: 1, baseType: !1382, size: 64, align: 8)
!1382 = !DIDerivedType(tag: DW_TAG_pointer_type, baseType: !1383, size: 64, dwarfAddressSpace: 0)
!1383 = !DIDerivedType(tag: DW_TAG_const_type, baseType: !1384)
!1384 = distinct !DICompositeType(tag: DW_TAG_structure_type, name: "RawArray<$G_T>", file: !100, size: 192, elements: !1385, identifier: "RawArray<Generic-_CNat5ArrayIG_E1TE>")
!1385 = !{!1386}
!1386 = !DIDerivedType(tag: DW_TAG_member, name: "$ti", scope: !1384, file: !100, baseType: !369, size: 64)
!1387 = !DIDerivedType(tag: DW_TAG_member, name: "start", scope: !1376, file: !269, line: 1, baseType: !371, size: 64, align: 8, offset: 64)
!1388 = !DIDerivedType(tag: DW_TAG_member, name: "len", scope: !1376, file: !269, line: 1, baseType: !371, size: 64, align: 8, offset: 128)
!1389 = !DISubroutineType(types: !1390)
!1390 = !{!139, !1201}
!1391 = !DISubprogram(name: "init", linkageName: "_CNat5ArrayIlE6<init>Hv", scope: !1376, file: !269, line: 98, type: !1389, scopeLine: 98, flags: DIFlagPrototyped, spFlags: 0)
!1392 = !{!1393, !1395}
!1393 = !DILocalVariable(name: "$G_0", scope: !1375, file: !100, type: !1394, flags: DIFlagArtificial)
!1394 = !DIDerivedType(tag: DW_TAG_typedef, name: "T", file: !100, baseType: !369)
!1395 = !DILocalVariable(name: "this", arg: 1, scope: !1375, file: !136, type: !1200, flags: DIFlagArtificial | DIFlagObjectPointer)
!1396 = !DILocation(line: 0, scope: !1375)
!1397 = !DILocation(line: 0, scope: !1375, isImplicitCode: true)
!1398 = !DILocation(line: 99, column: 9, scope: !1375)
!1399 = !DILocation(line: 100, column: 23, scope: !1375)
!1400 = !DILocation(line: 100, column: 9, scope: !1375)
!1401 = !DILocation(line: 101, column: 9, scope: !1375)
!1402 = distinct !DISubprogram(name: "isLegal", linkageName: "_CNat5ArrayIlE7isLegalHll", scope: !1376, file: !269, line: 653, type: !1403, scopeLine: 653, flags: DIFlagPrototyped, spFlags: DISPFlagDefinition, unit: !99, declaration: !1405, retainedNodes: !1406)
!1403 = !DISubroutineType(types: !1404)
!1404 = !{!209, !1201, !172, !172}
!1405 = !DISubprogram(name: "isLegal", linkageName: "_CNat5ArrayIlE7isLegalHll", scope: !1376, file: !269, line: 653, type: !1403, scopeLine: 653, flags: DIFlagPrototyped, spFlags: 0)
!1406 = !{!1407, !1408, !1409, !1410}
!1407 = !DILocalVariable(name: "$G_0", scope: !1402, file: !100, type: !1394, flags: DIFlagArtificial)
!1408 = !DILocalVariable(name: "this", arg: 1, scope: !1402, file: !136, type: !1200, flags: DIFlagArtificial | DIFlagObjectPointer)
!1409 = !DILocalVariable(name: "start_", arg: 2, scope: !1402, file: !269, line: 653, type: !371)
!1410 = !DILocalVariable(name: "end_", arg: 3, scope: !1402, file: !269, line: 653, type: !371)
!1411 = !{i32 0, %"record.std.core:Array<T>" undef}
!1412 = !DILocation(line: 0, scope: !1402)
!1413 = !DILocation(line: 653, column: 32, scope: !1402)
!1414 = !DILocation(line: 653, column: 47, scope: !1402)
!1415 = !DILocation(line: 0, scope: !1402, isImplicitCode: true)
!1416 = !DILocation(line: 654, column: 9, scope: !1402)
!1417 = !DILocation(line: 654, column: 24, scope: !1402)
!1418 = !DILocation(line: 654, column: 50, scope: !1402)
!1419 = !{i64 0, i64 -9223372036854775808}
!1420 = !DILocation(line: 654, column: 42, scope: !1402)
!1421 = distinct !DISubprogram(name: "normalize", linkageName: "_CNat5ArrayIlE9normalizeHRNat5RangeIlE", scope: !1376, file: !269, line: 666, type: !1422, scopeLine: 666, flags: DIFlagPrototyped, spFlags: DISPFlagDefinition, unit: !99, declaration: !1956, retainedNodes: !1957)
!1422 = !DISubroutineType(types: !1423)
!1423 = !{!1424, !1201, !1428}
!1424 = distinct !DICompositeType(tag: DW_TAG_structure_type, name: "Tuple<Int64,Int64>", file: !100, size: 128, elements: !1425, identifier: "$0_Tuple(Int64,Int64)")
!1425 = !{!1426, !1427}
!1426 = !DIDerivedType(tag: DW_TAG_member, name: "_0", scope: !1424, file: !100, baseType: !172, size: 64, align: 8)
!1427 = !DIDerivedType(tag: DW_TAG_member, name: "_1", scope: !1424, file: !100, baseType: !172, size: 64, align: 8, offset: 64)
!1428 = distinct !DICompositeType(tag: DW_TAG_structure_type, name: "Range<Int64>", scope: !193, file: !1429, line: 12, size: 256, align: 8, elements: !1430, identifier: "$0_Struct-_CNat5RangeIG_E<Int64>")
!1429 = !DIFile(filename: "range.cj", directory: "std.core")
!1430 = !{!1431, !1457, !1947, !1948, !1949, !1950, !1951, !1952, !1954, !1955}
!1431 = !DIDerivedType(tag: DW_TAG_inheritance, scope: !1428, baseType: !1432, extraData: i32 0)
!1432 = !DIDerivedType(tag: DW_TAG_typedef, name: "Iterable<Int64>", file: !233, baseType: !1433)
!1433 = distinct !DICompositeType(tag: DW_TAG_class_type, name: "Interface$Iterable<Int64>", scope: !193, file: !233, line: 14, size: 64, flags: DIFlagTypePassByReference, elements: !1434, identifier: "Class-_CNat8IterableIG_E<Int64>")
!1434 = !{!1435, !1443, !1450}
!1435 = !DISubprogram(name: "iterator", linkageName: "_CNat8IterableIG_E8iteratorHv", scope: !1433, file: !233, type: !1436, virtualIndex: 0, flags: DIFlagPrototyped, spFlags: DISPFlagPureVirtual)
!1436 = !DISubroutineType(types: !1437)
!1437 = !{!1438, !1442}
!1438 = distinct !DICompositeType(tag: DW_TAG_class_type, name: "Iterator<Int64>", scope: !193, file: !233, line: 31, size: 64, flags: DIFlagTypePassByReference, elements: !1439, identifier: "Class-_CNat8IteratorIG_E<Int64>")
!1439 = !{!1440, !1441}
!1440 = !DIDerivedType(tag: DW_TAG_inheritance, scope: !1438, baseType: !188, extraData: i32 0)
!1441 = !DIDerivedType(tag: DW_TAG_inheritance, scope: !1438, baseType: !1433, extraData: i32 0)
!1442 = !DIDerivedType(tag: DW_TAG_ptr_to_member_type, baseType: !1433, align: 64, flags: DIFlagArtificial | DIFlagObjectPointer, extraData: !1433)
!1443 = !DISubprogram(name: "iterator", linkageName: "_CNat8IterableIG_E8iteratorHWLEv", scope: !1433, file: !233, type: !1444, flags: DIFlagPrototyped, spFlags: 0)
!1444 = !DISubroutineType(types: !1445)
!1445 = !{!1446, !1442}
!1446 = distinct !DICompositeType(tag: DW_TAG_class_type, name: "Iterator<Int64>", scope: !193, file: !233, line: 31, size: 64, flags: DIFlagTypePassByReference, elements: !1447, identifier: "Class-_CNat8IteratorIG_E<Int64> @local!")
!1447 = !{!1448, !1449}
!1448 = !DIDerivedType(tag: DW_TAG_inheritance, scope: !1446, baseType: !188, extraData: i32 0)
!1449 = !DIDerivedType(tag: DW_TAG_inheritance, scope: !1446, baseType: !1433, extraData: i32 0)
!1450 = !DISubprogram(name: "iterator", linkageName: "_CNat8IterableIG_E8iteratorHWlEv", scope: !1433, file: !233, type: !1451, flags: DIFlagPrototyped, spFlags: 0)
!1451 = !DISubroutineType(types: !1452)
!1452 = !{!1453, !1442}
!1453 = distinct !DICompositeType(tag: DW_TAG_class_type, name: "Iterator<Int64>", scope: !193, file: !233, line: 31, size: 64, flags: DIFlagTypePassByReference, elements: !1454, identifier: "Class-_CNat8IteratorIG_E<Int64> @local?")
!1454 = !{!1455, !1456}
!1455 = !DIDerivedType(tag: DW_TAG_inheritance, scope: !1453, baseType: !188, extraData: i32 0)
!1456 = !DIDerivedType(tag: DW_TAG_inheritance, scope: !1453, baseType: !1433, extraData: i32 0)
!1457 = !DIDerivedType(tag: DW_TAG_inheritance, scope: !1428, baseType: !1458, extraData: i32 0)
!1458 = !DIDerivedType(tag: DW_TAG_typedef, name: "Equatable<std.core::Range<$G_T>>", file: !199, baseType: !1459)
!1459 = distinct !DICompositeType(tag: DW_TAG_class_type, name: "Interface$Equatable<std.core::Range<$G_T>>", scope: !193, file: !199, line: 39, size: 64, flags: DIFlagTypePassByReference, elements: !1460, identifier: "Class-_CNat9EquatableIG_E<Struct-_CNat5RangeIG_E<Generic-_CNatXRNat5RangeIG_EUequatable$K_1TE>>")
!1460 = !{!1461, !1921, !1936, !1940, !1943, !1946}
!1461 = !DIDerivedType(tag: DW_TAG_inheritance, scope: !1459, baseType: !1462, extraData: i32 0)
!1462 = !DIDerivedType(tag: DW_TAG_typedef, name: "Equal<std.core::Range<$G_T>>", file: !199, baseType: !1463)
!1463 = distinct !DICompositeType(tag: DW_TAG_class_type, name: "Interface$Equal<std.core::Range<$G_T>>", scope: !193, file: !199, line: 11, size: 64, flags: DIFlagTypePassByReference, elements: !1464, identifier: "Class-_CNat5EqualIG_E<Struct-_CNat5RangeIG_E<Generic-_CNatXRNat5RangeIG_EUequatable$K_1TE>>")
!1464 = !{!1465, !1886, !1903, !1920}
!1465 = !DISubprogram(name: "==", linkageName: "_CNat5EqualIG_EeqHG_", scope: !1463, file: !199, type: !1466, virtualIndex: 0, flags: DIFlagPrototyped, spFlags: DISPFlagPureVirtual)
!1466 = !DISubroutineType(types: !1467)
!1467 = !{!209, !1468, !1469}
!1468 = !DIDerivedType(tag: DW_TAG_ptr_to_member_type, baseType: !1463, align: 64, flags: DIFlagArtificial | DIFlagObjectPointer, extraData: !1463)
!1469 = distinct !DICompositeType(tag: DW_TAG_structure_type, name: "Range<$G_T>", scope: !193, file: !1429, line: 12, size: 448, elements: !1470, identifier: "Struct-_CNat5RangeIG_E<Generic-_CNatXRNat5RangeIG_EUequatable$K_1TE>")
!1470 = !{!1471, !1498, !1499, !1500, !1503, !1504, !1838, !1839, !1840, !1841, !1842, !1843}
!1471 = !DIDerivedType(tag: DW_TAG_inheritance, scope: !1469, baseType: !1472, extraData: i32 0)
!1472 = !DIDerivedType(tag: DW_TAG_typedef, name: "Iterable<$G_T>", file: !233, baseType: !1473)
!1473 = distinct !DICompositeType(tag: DW_TAG_class_type, name: "Interface$Iterable<$G_T>", scope: !193, file: !233, line: 14, size: 64, flags: DIFlagTypePassByReference, elements: !1474, identifier: "Class-_CNat8IterableIG_E<Generic-_CNatXRNat5RangeIG_EUequatable$K_1TE>")
!1474 = !{!1475, !1483, !1490, !1497}
!1475 = !DISubprogram(name: "iterator", linkageName: "_CNat8IterableIG_E8iteratorHv", scope: !1473, file: !233, type: !1476, virtualIndex: 0, flags: DIFlagPrototyped, spFlags: DISPFlagPureVirtual)
!1476 = !DISubroutineType(types: !1477)
!1477 = !{!1478, !1482}
!1478 = distinct !DICompositeType(tag: DW_TAG_class_type, name: "Iterator<$G_T>", scope: !193, file: !233, line: 31, size: 64, flags: DIFlagTypePassByReference, elements: !1479, identifier: "Class-_CNat8IteratorIG_E<Generic-_CNatXRNat5RangeIG_EUequatable$K_1TE>")
!1479 = !{!1480, !1481}
!1480 = !DIDerivedType(tag: DW_TAG_inheritance, scope: !1478, baseType: !188, extraData: i32 0)
!1481 = !DIDerivedType(tag: DW_TAG_inheritance, scope: !1478, baseType: !1473, extraData: i32 0)
!1482 = !DIDerivedType(tag: DW_TAG_ptr_to_member_type, baseType: !1473, align: 64, flags: DIFlagArtificial | DIFlagObjectPointer, extraData: !1473)
!1483 = !DISubprogram(name: "iterator", linkageName: "_CNat8IterableIG_E8iteratorHWLEv", scope: !1473, file: !233, type: !1484, flags: DIFlagPrototyped, spFlags: 0)
!1484 = !DISubroutineType(types: !1485)
!1485 = !{!1486, !1482}
!1486 = distinct !DICompositeType(tag: DW_TAG_class_type, name: "Iterator<$G_T>", scope: !193, file: !233, line: 31, size: 64, flags: DIFlagTypePassByReference, elements: !1487, identifier: "Class-_CNat8IteratorIG_E<Generic-_CNatXRNat5RangeIG_EUequatable$K_1TE> @local!")
!1487 = !{!1488, !1489}
!1488 = !DIDerivedType(tag: DW_TAG_inheritance, scope: !1486, baseType: !188, extraData: i32 0)
!1489 = !DIDerivedType(tag: DW_TAG_inheritance, scope: !1486, baseType: !1473, extraData: i32 0)
!1490 = !DISubprogram(name: "iterator", linkageName: "_CNat8IterableIG_E8iteratorHWlEv", scope: !1473, file: !233, type: !1491, flags: DIFlagPrototyped, spFlags: 0)
!1491 = !DISubroutineType(types: !1492)
!1492 = !{!1493, !1482}
!1493 = distinct !DICompositeType(tag: DW_TAG_class_type, name: "Iterator<$G_T>", scope: !193, file: !233, line: 31, size: 64, flags: DIFlagTypePassByReference, elements: !1494, identifier: "Class-_CNat8IteratorIG_E<Generic-_CNatXRNat5RangeIG_EUequatable$K_1TE> @local?")
!1494 = !{!1495, !1496}
!1495 = !DIDerivedType(tag: DW_TAG_inheritance, scope: !1493, baseType: !188, extraData: i32 0)
!1496 = !DIDerivedType(tag: DW_TAG_inheritance, scope: !1493, baseType: !1473, extraData: i32 0)
!1497 = !DISubprogram(name: "$GetGenericDef", linkageName: "$GetGenericDef", scope: !1473, file: !100, type: !302, flags: DIFlagPrototyped, spFlags: 0)
!1498 = !DIDerivedType(tag: DW_TAG_inheritance, scope: !1469, baseType: !1459, extraData: i32 0)
!1499 = !DIDerivedType(tag: DW_TAG_inheritance, scope: !1469, baseType: !756, extraData: i32 0)
!1500 = !DIDerivedType(tag: DW_TAG_inheritance, scope: !1469, baseType: !1501, extraData: i32 0)
!1501 = !DIDerivedType(tag: DW_TAG_typedef, name: "Copyable", file: !269, baseType: !1502)
!1502 = distinct !DICompositeType(tag: DW_TAG_class_type, name: "Interface$Copyable", scope: !193, file: !269, line: 1776, size: 64, flags: DIFlagTypePassByReference, elements: !6, identifier: "Class-_CNat8CopyableE")
!1503 = !DIDerivedType(tag: DW_TAG_member, name: "$ti", scope: !1469, file: !1429, baseType: !369, size: 64)
!1504 = !DIDerivedType(tag: DW_TAG_member, name: "start", scope: !1469, file: !1429, line: 13, baseType: !1505, size: 64, offset: 64)
!1505 = distinct !DICompositeType(tag: DW_TAG_structure_type, name: "$G_T", file: !100, size: 64, elements: !1506, identifier: "_CNat5RangeIG_E1TE")
!1506 = !{!1507, !1508, !1836, !1837}
!1507 = !DIDerivedType(tag: DW_TAG_member, name: "$ti", scope: !1505, file: !100, baseType: !369, size: 64)
!1508 = !DIDerivedType(tag: DW_TAG_inheritance, scope: !1505, baseType: !1509, extraData: i32 0)
!1509 = !DIDerivedType(tag: DW_TAG_typedef, name: "Comparable<$G_T>", file: !110, baseType: !1510)
!1510 = distinct !DICompositeType(tag: DW_TAG_class_type, name: "Interface$Comparable<$G_T>", scope: !193, file: !110, line: 229, size: 64, flags: DIFlagTypePassByReference, elements: !1511, identifier: "Class-_CNat10ComparableIG_E<Generic-_CNat5RangeIG_E1TE>")
!1511 = !{!1512, !1599, !1623, !1647, !1671, !1695, !1699, !1702, !1703, !1704, !1705, !1706, !1709, !1712, !1713, !1714, !1715, !1716}
!1512 = !DIDerivedType(tag: DW_TAG_inheritance, scope: !1510, baseType: !1513, extraData: i32 0)
!1513 = !DIDerivedType(tag: DW_TAG_typedef, name: "Equatable<$G_T>", file: !199, baseType: !1514)
!1514 = distinct !DICompositeType(tag: DW_TAG_class_type, name: "Interface$Equatable<$G_T>", scope: !193, file: !199, line: 39, size: 64, flags: DIFlagTypePassByReference, elements: !1515, identifier: "Class-_CNat9EquatableIG_E<Generic-_CNat5RangeIG_E1TE>")
!1515 = !{!1516, !1573, !1588, !1592, !1595, !1598}
!1516 = !DIDerivedType(tag: DW_TAG_inheritance, scope: !1514, baseType: !1517, extraData: i32 0)
!1517 = !DIDerivedType(tag: DW_TAG_typedef, name: "Equal<$G_T>", file: !199, baseType: !1518)
!1518 = distinct !DICompositeType(tag: DW_TAG_class_type, name: "Interface$Equal<$G_T>", scope: !193, file: !199, line: 11, size: 64, flags: DIFlagTypePassByReference, elements: !1519, identifier: "Class-_CNat5EqualIG_E<Generic-_CNat5RangeIG_E1TE>")
!1519 = !{!1520, !1524, !1563, !1572}
!1520 = !DISubprogram(name: "==", linkageName: "_CNat5EqualIG_EeqHG_", scope: !1518, file: !199, type: !1521, virtualIndex: 0, flags: DIFlagPrototyped, spFlags: DISPFlagPureVirtual)
!1521 = !DISubroutineType(types: !1522)
!1522 = !{!209, !1523, !1505}
!1523 = !DIDerivedType(tag: DW_TAG_ptr_to_member_type, baseType: !1518, align: 64, flags: DIFlagArtificial | DIFlagObjectPointer, extraData: !1518)
!1524 = !DISubprogram(name: "==", linkageName: "_CNat5EqualIG_EeqHWLEG_QLE", scope: !1518, file: !199, type: !1525, flags: DIFlagPrototyped, spFlags: 0)
!1525 = !DISubroutineType(types: !1526)
!1526 = !{!209, !1523, !1527}
!1527 = distinct !DICompositeType(tag: DW_TAG_structure_type, name: "$G_T", file: !100, size: 64, elements: !1528, identifier: "_CNat5RangeIG_E1TE")
!1528 = !{!1529, !1530, !1531, !1562}
!1529 = !DIDerivedType(tag: DW_TAG_member, name: "$ti", scope: !1527, file: !100, baseType: !369, size: 64)
!1530 = !DIDerivedType(tag: DW_TAG_inheritance, scope: !1527, baseType: !1510, extraData: i32 0)
!1531 = !DIDerivedType(tag: DW_TAG_inheritance, scope: !1527, baseType: !1532, extraData: i32 0)
!1532 = !DIDerivedType(tag: DW_TAG_typedef, name: "Countable<$G_T>", file: !1533, baseType: !1534)
!1533 = !DIFile(filename: "countable.cj", directory: "std.core")
!1534 = distinct !DICompositeType(tag: DW_TAG_class_type, name: "Interface$Countable<$G_T>", scope: !193, file: !1533, line: 14, size: 64, flags: DIFlagTypePassByReference, elements: !1535, identifier: "Class-_CNat9CountableIG_E<Generic-_CNat5RangeIG_E1TE>")
!1535 = !{!1536, !1540, !1543}
!1536 = !DISubprogram(name: "next", linkageName: "_CNat9CountableIG_E4nextHl", scope: !1534, file: !1533, type: !1537, virtualIndex: 0, flags: DIFlagPrototyped, spFlags: DISPFlagPureVirtual)
!1537 = !DISubroutineType(types: !1538)
!1538 = !{!1505, !1539, !172}
!1539 = !DIDerivedType(tag: DW_TAG_ptr_to_member_type, baseType: !1534, align: 64, flags: DIFlagArtificial | DIFlagObjectPointer, extraData: !1534)
!1540 = !DISubprogram(name: "position", linkageName: "_CNat9CountableIG_E8positionHv", scope: !1534, file: !1533, type: !1541, virtualIndex: 0, flags: DIFlagPrototyped, spFlags: DISPFlagPureVirtual)
!1541 = !DISubroutineType(types: !1542)
!1542 = !{!172, !1539}
!1543 = !DISubprogram(name: "$GetGenericDef", linkageName: "$GetGenericDef", scope: !1534, file: !100, type: !1544, flags: DIFlagPrototyped, spFlags: 0)
!1544 = !DISubroutineType(types: !1545)
!1545 = !{!1546}
!1546 = !DIDerivedType(tag: DW_TAG_typedef, name: "Countable<$G_T>", file: !1533, baseType: !1547)
!1547 = distinct !DICompositeType(tag: DW_TAG_class_type, name: "Interface$Countable<$G_T>", scope: !193, file: !1533, line: 14, size: 64, flags: DIFlagTypePassByReference, elements: !1548, identifier: "Class-_CNat9CountableIG_E<Generic-_CNat9CountableIG_E1TE>")
!1548 = !{!1549, !1556, !1559}
!1549 = !DISubprogram(name: "next", linkageName: "_CNat9CountableIG_E4nextHl", scope: !1547, file: !1533, type: !1550, virtualIndex: 0, flags: DIFlagPrototyped, spFlags: DISPFlagPureVirtual)
!1550 = !DISubroutineType(types: !1551)
!1551 = !{!1552, !1555, !172}
!1552 = distinct !DICompositeType(tag: DW_TAG_structure_type, name: "$G_T", file: !100, size: 64, elements: !1553, identifier: "_CNat9CountableIG_E1TE")
!1553 = !{!1554}
!1554 = !DIDerivedType(tag: DW_TAG_member, name: "$ti", scope: !1552, file: !100, baseType: !369, size: 64)
!1555 = !DIDerivedType(tag: DW_TAG_ptr_to_member_type, baseType: !1547, align: 64, flags: DIFlagArtificial | DIFlagObjectPointer, extraData: !1547)
!1556 = !DISubprogram(name: "position", linkageName: "_CNat9CountableIG_E8positionHv", scope: !1547, file: !1533, type: !1557, virtualIndex: 0, flags: DIFlagPrototyped, spFlags: DISPFlagPureVirtual)
!1557 = !DISubroutineType(types: !1558)
!1558 = !{!172, !1555}
!1559 = !DISubprogram(name: "$GetGenericDef", linkageName: "$GetGenericDef", scope: !1547, file: !100, type: !1560, flags: DIFlagPrototyped, spFlags: 0)
!1560 = !DISubroutineType(types: !1561)
!1561 = !{!1547}
!1562 = !DIDerivedType(tag: DW_TAG_inheritance, scope: !1527, baseType: !1514, extraData: i32 0)
!1563 = !DISubprogram(name: "==", linkageName: "_CNat5EqualIG_EeqHWlEG_QlE", scope: !1518, file: !199, type: !1564, flags: DIFlagPrototyped, spFlags: 0)
!1564 = !DISubroutineType(types: !1565)
!1565 = !{!209, !1523, !1566}
!1566 = distinct !DICompositeType(tag: DW_TAG_structure_type, name: "$G_T", file: !100, size: 64, elements: !1567, identifier: "_CNat5RangeIG_E1TE")
!1567 = !{!1568, !1569, !1570, !1571}
!1568 = !DIDerivedType(tag: DW_TAG_member, name: "$ti", scope: !1566, file: !100, baseType: !369, size: 64)
!1569 = !DIDerivedType(tag: DW_TAG_inheritance, scope: !1566, baseType: !1510, extraData: i32 0)
!1570 = !DIDerivedType(tag: DW_TAG_inheritance, scope: !1566, baseType: !1532, extraData: i32 0)
!1571 = !DIDerivedType(tag: DW_TAG_inheritance, scope: !1566, baseType: !1514, extraData: i32 0)
!1572 = !DISubprogram(name: "$GetGenericDef", linkageName: "$GetGenericDef", scope: !1518, file: !100, type: !412, flags: DIFlagPrototyped, spFlags: 0)
!1573 = !DIDerivedType(tag: DW_TAG_inheritance, scope: !1514, baseType: !1574, extraData: i32 0)
!1574 = !DIDerivedType(tag: DW_TAG_typedef, name: "NotEqual<$G_T>", file: !199, baseType: !1575)
!1575 = distinct !DICompositeType(tag: DW_TAG_class_type, name: "Interface$NotEqual<$G_T>", scope: !193, file: !199, line: 25, size: 64, flags: DIFlagTypePassByReference, elements: !1576, identifier: "Class-_CNat8NotEqualIG_E<Generic-_CNat5RangeIG_E1TE>")
!1576 = !{!1577, !1581, !1584, !1587}
!1577 = !DISubprogram(name: "!=", linkageName: "_CNat8NotEqualIG_EneHG_", scope: !1575, file: !199, type: !1578, virtualIndex: 0, flags: DIFlagPrototyped, spFlags: DISPFlagPureVirtual)
!1578 = !DISubroutineType(types: !1579)
!1579 = !{!209, !1580, !1505}
!1580 = !DIDerivedType(tag: DW_TAG_ptr_to_member_type, baseType: !1575, align: 64, flags: DIFlagArtificial | DIFlagObjectPointer, extraData: !1575)
!1581 = !DISubprogram(name: "!=", linkageName: "_CNat8NotEqualIG_EneHWLEG_QLE", scope: !1575, file: !199, type: !1582, flags: DIFlagPrototyped, spFlags: 0)
!1582 = !DISubroutineType(types: !1583)
!1583 = !{!209, !1580, !1527}
!1584 = !DISubprogram(name: "!=", linkageName: "_CNat8NotEqualIG_EneHWlEG_QlE", scope: !1575, file: !199, type: !1585, flags: DIFlagPrototyped, spFlags: 0)
!1585 = !DISubroutineType(types: !1586)
!1586 = !{!209, !1580, !1566}
!1587 = !DISubprogram(name: "$GetGenericDef", linkageName: "$GetGenericDef", scope: !1575, file: !100, type: !454, flags: DIFlagPrototyped, spFlags: 0)
!1588 = !DISubprogram(name: "!=", linkageName: "_CNat9EquatableIG_EneHG_", scope: !1514, file: !199, type: !1589, flags: DIFlagPrototyped, spFlags: 0)
!1589 = !DISubroutineType(types: !1590)
!1590 = !{!209, !1591, !1505}
!1591 = !DIDerivedType(tag: DW_TAG_ptr_to_member_type, baseType: !1514, align: 64, flags: DIFlagArtificial | DIFlagObjectPointer, extraData: !1514)
!1592 = !DISubprogram(name: "!=", linkageName: "_CNat9EquatableIG_EneHWLEG_QLE", scope: !1514, file: !199, type: !1593, flags: DIFlagPrototyped, spFlags: 0)
!1593 = !DISubroutineType(types: !1594)
!1594 = !{!209, !1591, !1527}
!1595 = !DISubprogram(name: "!=", linkageName: "_CNat9EquatableIG_EneHWlEG_QlE", scope: !1514, file: !199, type: !1596, flags: DIFlagPrototyped, spFlags: 0)
!1596 = !DISubroutineType(types: !1597)
!1597 = !{!209, !1591, !1566}
!1598 = !DISubprogram(name: "$GetGenericDef", linkageName: "$GetGenericDef", scope: !1514, file: !100, type: !492, flags: DIFlagPrototyped, spFlags: 0)
!1599 = !DIDerivedType(tag: DW_TAG_inheritance, scope: !1510, baseType: !1600, extraData: i32 0)
!1600 = !DIDerivedType(tag: DW_TAG_typedef, name: "Greater<$G_T>", file: !110, baseType: !1601)
!1601 = distinct !DICompositeType(tag: DW_TAG_class_type, name: "Interface$Greater<$G_T>", scope: !193, file: !110, line: 217, size: 64, flags: DIFlagTypePassByReference, elements: !1602, identifier: "Class-_CNat7GreaterIG_E<Generic-_CNat5RangeIG_E1TE>")
!1602 = !{!1603, !1607}
!1603 = !DISubprogram(name: ">", linkageName: "_CNat7GreaterIG_EgtHG_", scope: !1601, file: !110, type: !1604, virtualIndex: 0, flags: DIFlagPrototyped, spFlags: DISPFlagPureVirtual)
!1604 = !DISubroutineType(types: !1605)
!1605 = !{!209, !1606, !1505}
!1606 = !DIDerivedType(tag: DW_TAG_ptr_to_member_type, baseType: !1601, align: 64, flags: DIFlagArtificial | DIFlagObjectPointer, extraData: !1601)
!1607 = !DISubprogram(name: "$GetGenericDef", linkageName: "$GetGenericDef", scope: !1601, file: !100, type: !1608, flags: DIFlagPrototyped, spFlags: 0)
!1608 = !DISubroutineType(types: !1609)
!1609 = !{!1610}
!1610 = !DIDerivedType(tag: DW_TAG_typedef, name: "Greater<$G_T>", file: !110, baseType: !1611)
!1611 = distinct !DICompositeType(tag: DW_TAG_class_type, name: "Interface$Greater<$G_T>", scope: !193, file: !110, line: 217, size: 64, flags: DIFlagTypePassByReference, elements: !1612, identifier: "Class-_CNat7GreaterIG_E<Generic-_CNat7GreaterIG_E1TE>")
!1612 = !{!1613, !1620}
!1613 = !DISubprogram(name: ">", linkageName: "_CNat7GreaterIG_EgtHG_", scope: !1611, file: !110, type: !1614, virtualIndex: 0, flags: DIFlagPrototyped, spFlags: DISPFlagPureVirtual)
!1614 = !DISubroutineType(types: !1615)
!1615 = !{!209, !1616, !1617}
!1616 = !DIDerivedType(tag: DW_TAG_ptr_to_member_type, baseType: !1611, align: 64, flags: DIFlagArtificial | DIFlagObjectPointer, extraData: !1611)
!1617 = distinct !DICompositeType(tag: DW_TAG_structure_type, name: "$G_T", file: !100, size: 64, elements: !1618, identifier: "_CNat7GreaterIG_E1TE")
!1618 = !{!1619}
!1619 = !DIDerivedType(tag: DW_TAG_member, name: "$ti", scope: !1617, file: !100, baseType: !369, size: 64)
!1620 = !DISubprogram(name: "$GetGenericDef", linkageName: "$GetGenericDef", scope: !1611, file: !100, type: !1621, flags: DIFlagPrototyped, spFlags: 0)
!1621 = !DISubroutineType(types: !1622)
!1622 = !{!1611}
!1623 = !DIDerivedType(tag: DW_TAG_inheritance, scope: !1510, baseType: !1624, extraData: i32 0)
!1624 = !DIDerivedType(tag: DW_TAG_typedef, name: "GreaterOrEqual<$G_T>", file: !110, baseType: !1625)
!1625 = distinct !DICompositeType(tag: DW_TAG_class_type, name: "Interface$GreaterOrEqual<$G_T>", scope: !193, file: !110, line: 225, size: 64, flags: DIFlagTypePassByReference, elements: !1626, identifier: "Class-_CNat14GreaterOrEqualIG_E<Generic-_CNat5RangeIG_E1TE>")
!1626 = !{!1627, !1631}
!1627 = !DISubprogram(name: ">=", linkageName: "_CNat14GreaterOrEqualIG_EgeHG_", scope: !1625, file: !110, type: !1628, virtualIndex: 0, flags: DIFlagPrototyped, spFlags: DISPFlagPureVirtual)
!1628 = !DISubroutineType(types: !1629)
!1629 = !{!209, !1630, !1505}
!1630 = !DIDerivedType(tag: DW_TAG_ptr_to_member_type, baseType: !1625, align: 64, flags: DIFlagArtificial | DIFlagObjectPointer, extraData: !1625)
!1631 = !DISubprogram(name: "$GetGenericDef", linkageName: "$GetGenericDef", scope: !1625, file: !100, type: !1632, flags: DIFlagPrototyped, spFlags: 0)
!1632 = !DISubroutineType(types: !1633)
!1633 = !{!1634}
!1634 = !DIDerivedType(tag: DW_TAG_typedef, name: "GreaterOrEqual<$G_T>", file: !110, baseType: !1635)
!1635 = distinct !DICompositeType(tag: DW_TAG_class_type, name: "Interface$GreaterOrEqual<$G_T>", scope: !193, file: !110, line: 225, size: 64, flags: DIFlagTypePassByReference, elements: !1636, identifier: "Class-_CNat14GreaterOrEqualIG_E<Generic-_CNat14GreaterOrEqualIG_E1TE>")
!1636 = !{!1637, !1644}
!1637 = !DISubprogram(name: ">=", linkageName: "_CNat14GreaterOrEqualIG_EgeHG_", scope: !1635, file: !110, type: !1638, virtualIndex: 0, flags: DIFlagPrototyped, spFlags: DISPFlagPureVirtual)
!1638 = !DISubroutineType(types: !1639)
!1639 = !{!209, !1640, !1641}
!1640 = !DIDerivedType(tag: DW_TAG_ptr_to_member_type, baseType: !1635, align: 64, flags: DIFlagArtificial | DIFlagObjectPointer, extraData: !1635)
!1641 = distinct !DICompositeType(tag: DW_TAG_structure_type, name: "$G_T", file: !100, size: 64, elements: !1642, identifier: "_CNat14GreaterOrEqualIG_E1TE")
!1642 = !{!1643}
!1643 = !DIDerivedType(tag: DW_TAG_member, name: "$ti", scope: !1641, file: !100, baseType: !369, size: 64)
!1644 = !DISubprogram(name: "$GetGenericDef", linkageName: "$GetGenericDef", scope: !1635, file: !100, type: !1645, flags: DIFlagPrototyped, spFlags: 0)
!1645 = !DISubroutineType(types: !1646)
!1646 = !{!1635}
!1647 = !DIDerivedType(tag: DW_TAG_inheritance, scope: !1510, baseType: !1648, extraData: i32 0)
!1648 = !DIDerivedType(tag: DW_TAG_typedef, name: "Less<$G_T>", file: !110, baseType: !1649)
!1649 = distinct !DICompositeType(tag: DW_TAG_class_type, name: "Interface$Less<$G_T>", scope: !193, file: !110, line: 213, size: 64, flags: DIFlagTypePassByReference, elements: !1650, identifier: "Class-_CNat4LessIG_E<Generic-_CNat5RangeIG_E1TE>")
!1650 = !{!1651, !1655}
!1651 = !DISubprogram(name: "<", linkageName: "_CNat4LessIG_EltHG_", scope: !1649, file: !110, type: !1652, virtualIndex: 0, flags: DIFlagPrototyped, spFlags: DISPFlagPureVirtual)
!1652 = !DISubroutineType(types: !1653)
!1653 = !{!209, !1654, !1505}
!1654 = !DIDerivedType(tag: DW_TAG_ptr_to_member_type, baseType: !1649, align: 64, flags: DIFlagArtificial | DIFlagObjectPointer, extraData: !1649)
!1655 = !DISubprogram(name: "$GetGenericDef", linkageName: "$GetGenericDef", scope: !1649, file: !100, type: !1656, flags: DIFlagPrototyped, spFlags: 0)
!1656 = !DISubroutineType(types: !1657)
!1657 = !{!1658}
!1658 = !DIDerivedType(tag: DW_TAG_typedef, name: "Less<$G_T>", file: !110, baseType: !1659)
!1659 = distinct !DICompositeType(tag: DW_TAG_class_type, name: "Interface$Less<$G_T>", scope: !193, file: !110, line: 213, size: 64, flags: DIFlagTypePassByReference, elements: !1660, identifier: "Class-_CNat4LessIG_E<Generic-_CNat4LessIG_E1TE>")
!1660 = !{!1661, !1668}
!1661 = !DISubprogram(name: "<", linkageName: "_CNat4LessIG_EltHG_", scope: !1659, file: !110, type: !1662, virtualIndex: 0, flags: DIFlagPrototyped, spFlags: DISPFlagPureVirtual)
!1662 = !DISubroutineType(types: !1663)
!1663 = !{!209, !1664, !1665}
!1664 = !DIDerivedType(tag: DW_TAG_ptr_to_member_type, baseType: !1659, align: 64, flags: DIFlagArtificial | DIFlagObjectPointer, extraData: !1659)
!1665 = distinct !DICompositeType(tag: DW_TAG_structure_type, name: "$G_T", file: !100, size: 64, elements: !1666, identifier: "_CNat4LessIG_E1TE")
!1666 = !{!1667}
!1667 = !DIDerivedType(tag: DW_TAG_member, name: "$ti", scope: !1665, file: !100, baseType: !369, size: 64)
!1668 = !DISubprogram(name: "$GetGenericDef", linkageName: "$GetGenericDef", scope: !1659, file: !100, type: !1669, flags: DIFlagPrototyped, spFlags: 0)
!1669 = !DISubroutineType(types: !1670)
!1670 = !{!1659}
!1671 = !DIDerivedType(tag: DW_TAG_inheritance, scope: !1510, baseType: !1672, extraData: i32 0)
!1672 = !DIDerivedType(tag: DW_TAG_typedef, name: "LessOrEqual<$G_T>", file: !110, baseType: !1673)
!1673 = distinct !DICompositeType(tag: DW_TAG_class_type, name: "Interface$LessOrEqual<$G_T>", scope: !193, file: !110, line: 221, size: 64, flags: DIFlagTypePassByReference, elements: !1674, identifier: "Class-_CNat11LessOrEqualIG_E<Generic-_CNat5RangeIG_E1TE>")
!1674 = !{!1675, !1679}
!1675 = !DISubprogram(name: "<=", linkageName: "_CNat11LessOrEqualIG_EleHG_", scope: !1673, file: !110, type: !1676, virtualIndex: 0, flags: DIFlagPrototyped, spFlags: DISPFlagPureVirtual)
!1676 = !DISubroutineType(types: !1677)
!1677 = !{!209, !1678, !1505}
!1678 = !DIDerivedType(tag: DW_TAG_ptr_to_member_type, baseType: !1673, align: 64, flags: DIFlagArtificial | DIFlagObjectPointer, extraData: !1673)
!1679 = !DISubprogram(name: "$GetGenericDef", linkageName: "$GetGenericDef", scope: !1673, file: !100, type: !1680, flags: DIFlagPrototyped, spFlags: 0)
!1680 = !DISubroutineType(types: !1681)
!1681 = !{!1682}
!1682 = !DIDerivedType(tag: DW_TAG_typedef, name: "LessOrEqual<$G_T>", file: !110, baseType: !1683)
!1683 = distinct !DICompositeType(tag: DW_TAG_class_type, name: "Interface$LessOrEqual<$G_T>", scope: !193, file: !110, line: 221, size: 64, flags: DIFlagTypePassByReference, elements: !1684, identifier: "Class-_CNat11LessOrEqualIG_E<Generic-_CNat11LessOrEqualIG_E1TE>")
!1684 = !{!1685, !1692}
!1685 = !DISubprogram(name: "<=", linkageName: "_CNat11LessOrEqualIG_EleHG_", scope: !1683, file: !110, type: !1686, virtualIndex: 0, flags: DIFlagPrototyped, spFlags: DISPFlagPureVirtual)
!1686 = !DISubroutineType(types: !1687)
!1687 = !{!209, !1688, !1689}
!1688 = !DIDerivedType(tag: DW_TAG_ptr_to_member_type, baseType: !1683, align: 64, flags: DIFlagArtificial | DIFlagObjectPointer, extraData: !1683)
!1689 = distinct !DICompositeType(tag: DW_TAG_structure_type, name: "$G_T", file: !100, size: 64, elements: !1690, identifier: "_CNat11LessOrEqualIG_E1TE")
!1690 = !{!1691}
!1691 = !DIDerivedType(tag: DW_TAG_member, name: "$ti", scope: !1689, file: !100, baseType: !369, size: 64)
!1692 = !DISubprogram(name: "$GetGenericDef", linkageName: "$GetGenericDef", scope: !1683, file: !100, type: !1693, flags: DIFlagPrototyped, spFlags: 0)
!1693 = !DISubroutineType(types: !1694)
!1694 = !{!1683}
!1695 = !DISubprogram(name: "compare", linkageName: "_CNat10ComparableIG_E7compareHG_", scope: !1510, file: !110, type: !1696, virtualIndex: 0, flags: DIFlagPrototyped, spFlags: DISPFlagPureVirtual)
!1696 = !DISubroutineType(types: !1697)
!1697 = !{!847, !1698, !1505}
!1698 = !DIDerivedType(tag: DW_TAG_ptr_to_member_type, baseType: !1510, align: 64, flags: DIFlagArtificial | DIFlagObjectPointer, extraData: !1510)
!1699 = !DISubprogram(name: "==", linkageName: "_CNat10ComparableIG_EeqHG_", scope: !1510, file: !110, type: !1700, flags: DIFlagPrototyped, spFlags: 0)
!1700 = !DISubroutineType(types: !1701)
!1701 = !{!209, !1698, !1505}
!1702 = !DISubprogram(name: "<", linkageName: "_CNat10ComparableIG_EltHG_", scope: !1510, file: !110, type: !1700, flags: DIFlagPrototyped, spFlags: 0)
!1703 = !DISubprogram(name: ">", linkageName: "_CNat10ComparableIG_EgtHG_", scope: !1510, file: !110, type: !1700, flags: DIFlagPrototyped, spFlags: 0)
!1704 = !DISubprogram(name: "<=", linkageName: "_CNat10ComparableIG_EleHG_", scope: !1510, file: !110, type: !1700, flags: DIFlagPrototyped, spFlags: 0)
!1705 = !DISubprogram(name: ">=", linkageName: "_CNat10ComparableIG_EgeHG_", scope: !1510, file: !110, type: !1700, flags: DIFlagPrototyped, spFlags: 0)
!1706 = !DISubprogram(name: "compare", linkageName: "_CNat10ComparableIG_E7compareHWlEG_QlE", scope: !1510, file: !110, type: !1707, flags: DIFlagPrototyped, spFlags: 0)
!1707 = !DISubroutineType(types: !1708)
!1708 = !{!847, !1698, !1566}
!1709 = !DISubprogram(name: "==", linkageName: "_CNat10ComparableIG_EeqHWlEG_QlE", scope: !1510, file: !110, type: !1710, flags: DIFlagPrototyped, spFlags: 0)
!1710 = !DISubroutineType(types: !1711)
!1711 = !{!209, !1698, !1566}
!1712 = !DISubprogram(name: "<", linkageName: "_CNat10ComparableIG_EltHWlEG_QlE", scope: !1510, file: !110, type: !1710, flags: DIFlagPrototyped, spFlags: 0)
!1713 = !DISubprogram(name: ">", linkageName: "_CNat10ComparableIG_EgtHWlEG_QlE", scope: !1510, file: !110, type: !1710, flags: DIFlagPrototyped, spFlags: 0)
!1714 = !DISubprogram(name: "<=", linkageName: "_CNat10ComparableIG_EleHWlEG_QlE", scope: !1510, file: !110, type: !1710, flags: DIFlagPrototyped, spFlags: 0)
!1715 = !DISubprogram(name: ">=", linkageName: "_CNat10ComparableIG_EgeHWlEG_QlE", scope: !1510, file: !110, type: !1710, flags: DIFlagPrototyped, spFlags: 0)
!1716 = !DISubprogram(name: "$GetGenericDef", linkageName: "$GetGenericDef", scope: !1510, file: !100, type: !1717, flags: DIFlagPrototyped, spFlags: 0)
!1717 = !DISubroutineType(types: !1718)
!1718 = !{!1719}
!1719 = !DIDerivedType(tag: DW_TAG_typedef, name: "Comparable<$G_T>", file: !110, baseType: !1720)
!1720 = distinct !DICompositeType(tag: DW_TAG_class_type, name: "Interface$Comparable<$G_T>", scope: !193, file: !110, line: 229, size: 64, flags: DIFlagTypePassByReference, elements: !1721, identifier: "Class-_CNat10ComparableIG_E<Generic-_CNat10ComparableIG_E1TE>")
!1721 = !{!1722, !1776, !1785, !1794, !1803, !1812, !1816, !1819, !1820, !1821, !1822, !1823, !1826, !1829, !1830, !1831, !1832, !1833}
!1722 = !DIDerivedType(tag: DW_TAG_inheritance, scope: !1720, baseType: !1723, extraData: i32 0)
!1723 = !DIDerivedType(tag: DW_TAG_typedef, name: "Equatable<$G_T>", file: !199, baseType: !1724)
!1724 = distinct !DICompositeType(tag: DW_TAG_class_type, name: "Interface$Equatable<$G_T>", scope: !193, file: !199, line: 39, size: 64, flags: DIFlagTypePassByReference, elements: !1725, identifier: "Class-_CNat9EquatableIG_E<Generic-_CNat10ComparableIG_E1TE>")
!1725 = !{!1726, !1750, !1765, !1769, !1772, !1775}
!1726 = !DIDerivedType(tag: DW_TAG_inheritance, scope: !1724, baseType: !1727, extraData: i32 0)
!1727 = !DIDerivedType(tag: DW_TAG_typedef, name: "Equal<$G_T>", file: !199, baseType: !1728)
!1728 = distinct !DICompositeType(tag: DW_TAG_class_type, name: "Interface$Equal<$G_T>", scope: !193, file: !199, line: 11, size: 64, flags: DIFlagTypePassByReference, elements: !1729, identifier: "Class-_CNat5EqualIG_E<Generic-_CNat10ComparableIG_E1TE>")
!1729 = !{!1730, !1737, !1743, !1749}
!1730 = !DISubprogram(name: "==", linkageName: "_CNat5EqualIG_EeqHG_", scope: !1728, file: !199, type: !1731, virtualIndex: 0, flags: DIFlagPrototyped, spFlags: DISPFlagPureVirtual)
!1731 = !DISubroutineType(types: !1732)
!1732 = !{!209, !1733, !1734}
!1733 = !DIDerivedType(tag: DW_TAG_ptr_to_member_type, baseType: !1728, align: 64, flags: DIFlagArtificial | DIFlagObjectPointer, extraData: !1728)
!1734 = distinct !DICompositeType(tag: DW_TAG_structure_type, name: "$G_T", file: !100, size: 64, elements: !1735, identifier: "_CNat10ComparableIG_E1TE")
!1735 = !{!1736}
!1736 = !DIDerivedType(tag: DW_TAG_member, name: "$ti", scope: !1734, file: !100, baseType: !369, size: 64)
!1737 = !DISubprogram(name: "==", linkageName: "_CNat5EqualIG_EeqHWLEG_QLE", scope: !1728, file: !199, type: !1738, flags: DIFlagPrototyped, spFlags: 0)
!1738 = !DISubroutineType(types: !1739)
!1739 = !{!209, !1733, !1740}
!1740 = distinct !DICompositeType(tag: DW_TAG_structure_type, name: "$G_T", file: !100, size: 64, elements: !1741, identifier: "_CNat10ComparableIG_E1TE")
!1741 = !{!1742}
!1742 = !DIDerivedType(tag: DW_TAG_member, name: "$ti", scope: !1740, file: !100, baseType: !369, size: 64)
!1743 = !DISubprogram(name: "==", linkageName: "_CNat5EqualIG_EeqHWlEG_QlE", scope: !1728, file: !199, type: !1744, flags: DIFlagPrototyped, spFlags: 0)
!1744 = !DISubroutineType(types: !1745)
!1745 = !{!209, !1733, !1746}
!1746 = distinct !DICompositeType(tag: DW_TAG_structure_type, name: "$G_T", file: !100, size: 64, elements: !1747, identifier: "_CNat10ComparableIG_E1TE")
!1747 = !{!1748}
!1748 = !DIDerivedType(tag: DW_TAG_member, name: "$ti", scope: !1746, file: !100, baseType: !369, size: 64)
!1749 = !DISubprogram(name: "$GetGenericDef", linkageName: "$GetGenericDef", scope: !1728, file: !100, type: !412, flags: DIFlagPrototyped, spFlags: 0)
!1750 = !DIDerivedType(tag: DW_TAG_inheritance, scope: !1724, baseType: !1751, extraData: i32 0)
!1751 = !DIDerivedType(tag: DW_TAG_typedef, name: "NotEqual<$G_T>", file: !199, baseType: !1752)
!1752 = distinct !DICompositeType(tag: DW_TAG_class_type, name: "Interface$NotEqual<$G_T>", scope: !193, file: !199, line: 25, size: 64, flags: DIFlagTypePassByReference, elements: !1753, identifier: "Class-_CNat8NotEqualIG_E<Generic-_CNat10ComparableIG_E1TE>")
!1753 = !{!1754, !1758, !1761, !1764}
!1754 = !DISubprogram(name: "!=", linkageName: "_CNat8NotEqualIG_EneHG_", scope: !1752, file: !199, type: !1755, virtualIndex: 0, flags: DIFlagPrototyped, spFlags: DISPFlagPureVirtual)
!1755 = !DISubroutineType(types: !1756)
!1756 = !{!209, !1757, !1734}
!1757 = !DIDerivedType(tag: DW_TAG_ptr_to_member_type, baseType: !1752, align: 64, flags: DIFlagArtificial | DIFlagObjectPointer, extraData: !1752)
!1758 = !DISubprogram(name: "!=", linkageName: "_CNat8NotEqualIG_EneHWLEG_QLE", scope: !1752, file: !199, type: !1759, flags: DIFlagPrototyped, spFlags: 0)
!1759 = !DISubroutineType(types: !1760)
!1760 = !{!209, !1757, !1740}
!1761 = !DISubprogram(name: "!=", linkageName: "_CNat8NotEqualIG_EneHWlEG_QlE", scope: !1752, file: !199, type: !1762, flags: DIFlagPrototyped, spFlags: 0)
!1762 = !DISubroutineType(types: !1763)
!1763 = !{!209, !1757, !1746}
!1764 = !DISubprogram(name: "$GetGenericDef", linkageName: "$GetGenericDef", scope: !1752, file: !100, type: !454, flags: DIFlagPrototyped, spFlags: 0)
!1765 = !DISubprogram(name: "!=", linkageName: "_CNat9EquatableIG_EneHG_", scope: !1724, file: !199, type: !1766, flags: DIFlagPrototyped, spFlags: 0)
!1766 = !DISubroutineType(types: !1767)
!1767 = !{!209, !1768, !1734}
!1768 = !DIDerivedType(tag: DW_TAG_ptr_to_member_type, baseType: !1724, align: 64, flags: DIFlagArtificial | DIFlagObjectPointer, extraData: !1724)
!1769 = !DISubprogram(name: "!=", linkageName: "_CNat9EquatableIG_EneHWLEG_QLE", scope: !1724, file: !199, type: !1770, flags: DIFlagPrototyped, spFlags: 0)
!1770 = !DISubroutineType(types: !1771)
!1771 = !{!209, !1768, !1740}
!1772 = !DISubprogram(name: "!=", linkageName: "_CNat9EquatableIG_EneHWlEG_QlE", scope: !1724, file: !199, type: !1773, flags: DIFlagPrototyped, spFlags: 0)
!1773 = !DISubroutineType(types: !1774)
!1774 = !{!209, !1768, !1746}
!1775 = !DISubprogram(name: "$GetGenericDef", linkageName: "$GetGenericDef", scope: !1724, file: !100, type: !492, flags: DIFlagPrototyped, spFlags: 0)
!1776 = !DIDerivedType(tag: DW_TAG_inheritance, scope: !1720, baseType: !1777, extraData: i32 0)
!1777 = !DIDerivedType(tag: DW_TAG_typedef, name: "Greater<$G_T>", file: !110, baseType: !1778)
!1778 = distinct !DICompositeType(tag: DW_TAG_class_type, name: "Interface$Greater<$G_T>", scope: !193, file: !110, line: 217, size: 64, flags: DIFlagTypePassByReference, elements: !1779, identifier: "Class-_CNat7GreaterIG_E<Generic-_CNat10ComparableIG_E1TE>")
!1779 = !{!1780, !1784}
!1780 = !DISubprogram(name: ">", linkageName: "_CNat7GreaterIG_EgtHG_", scope: !1778, file: !110, type: !1781, virtualIndex: 0, flags: DIFlagPrototyped, spFlags: DISPFlagPureVirtual)
!1781 = !DISubroutineType(types: !1782)
!1782 = !{!209, !1783, !1734}
!1783 = !DIDerivedType(tag: DW_TAG_ptr_to_member_type, baseType: !1778, align: 64, flags: DIFlagArtificial | DIFlagObjectPointer, extraData: !1778)
!1784 = !DISubprogram(name: "$GetGenericDef", linkageName: "$GetGenericDef", scope: !1778, file: !100, type: !1608, flags: DIFlagPrototyped, spFlags: 0)
!1785 = !DIDerivedType(tag: DW_TAG_inheritance, scope: !1720, baseType: !1786, extraData: i32 0)
!1786 = !DIDerivedType(tag: DW_TAG_typedef, name: "GreaterOrEqual<$G_T>", file: !110, baseType: !1787)
!1787 = distinct !DICompositeType(tag: DW_TAG_class_type, name: "Interface$GreaterOrEqual<$G_T>", scope: !193, file: !110, line: 225, size: 64, flags: DIFlagTypePassByReference, elements: !1788, identifier: "Class-_CNat14GreaterOrEqualIG_E<Generic-_CNat10ComparableIG_E1TE>")
!1788 = !{!1789, !1793}
!1789 = !DISubprogram(name: ">=", linkageName: "_CNat14GreaterOrEqualIG_EgeHG_", scope: !1787, file: !110, type: !1790, virtualIndex: 0, flags: DIFlagPrototyped, spFlags: DISPFlagPureVirtual)
!1790 = !DISubroutineType(types: !1791)
!1791 = !{!209, !1792, !1734}
!1792 = !DIDerivedType(tag: DW_TAG_ptr_to_member_type, baseType: !1787, align: 64, flags: DIFlagArtificial | DIFlagObjectPointer, extraData: !1787)
!1793 = !DISubprogram(name: "$GetGenericDef", linkageName: "$GetGenericDef", scope: !1787, file: !100, type: !1632, flags: DIFlagPrototyped, spFlags: 0)
!1794 = !DIDerivedType(tag: DW_TAG_inheritance, scope: !1720, baseType: !1795, extraData: i32 0)
!1795 = !DIDerivedType(tag: DW_TAG_typedef, name: "Less<$G_T>", file: !110, baseType: !1796)
!1796 = distinct !DICompositeType(tag: DW_TAG_class_type, name: "Interface$Less<$G_T>", scope: !193, file: !110, line: 213, size: 64, flags: DIFlagTypePassByReference, elements: !1797, identifier: "Class-_CNat4LessIG_E<Generic-_CNat10ComparableIG_E1TE>")
!1797 = !{!1798, !1802}
!1798 = !DISubprogram(name: "<", linkageName: "_CNat4LessIG_EltHG_", scope: !1796, file: !110, type: !1799, virtualIndex: 0, flags: DIFlagPrototyped, spFlags: DISPFlagPureVirtual)
!1799 = !DISubroutineType(types: !1800)
!1800 = !{!209, !1801, !1734}
!1801 = !DIDerivedType(tag: DW_TAG_ptr_to_member_type, baseType: !1796, align: 64, flags: DIFlagArtificial | DIFlagObjectPointer, extraData: !1796)
!1802 = !DISubprogram(name: "$GetGenericDef", linkageName: "$GetGenericDef", scope: !1796, file: !100, type: !1656, flags: DIFlagPrototyped, spFlags: 0)
!1803 = !DIDerivedType(tag: DW_TAG_inheritance, scope: !1720, baseType: !1804, extraData: i32 0)
!1804 = !DIDerivedType(tag: DW_TAG_typedef, name: "LessOrEqual<$G_T>", file: !110, baseType: !1805)
!1805 = distinct !DICompositeType(tag: DW_TAG_class_type, name: "Interface$LessOrEqual<$G_T>", scope: !193, file: !110, line: 221, size: 64, flags: DIFlagTypePassByReference, elements: !1806, identifier: "Class-_CNat11LessOrEqualIG_E<Generic-_CNat10ComparableIG_E1TE>")
!1806 = !{!1807, !1811}
!1807 = !DISubprogram(name: "<=", linkageName: "_CNat11LessOrEqualIG_EleHG_", scope: !1805, file: !110, type: !1808, virtualIndex: 0, flags: DIFlagPrototyped, spFlags: DISPFlagPureVirtual)
!1808 = !DISubroutineType(types: !1809)
!1809 = !{!209, !1810, !1734}
!1810 = !DIDerivedType(tag: DW_TAG_ptr_to_member_type, baseType: !1805, align: 64, flags: DIFlagArtificial | DIFlagObjectPointer, extraData: !1805)
!1811 = !DISubprogram(name: "$GetGenericDef", linkageName: "$GetGenericDef", scope: !1805, file: !100, type: !1680, flags: DIFlagPrototyped, spFlags: 0)
!1812 = !DISubprogram(name: "compare", linkageName: "_CNat10ComparableIG_E7compareHG_", scope: !1720, file: !110, type: !1813, virtualIndex: 0, flags: DIFlagPrototyped, spFlags: DISPFlagPureVirtual)
!1813 = !DISubroutineType(types: !1814)
!1814 = !{!847, !1815, !1734}
!1815 = !DIDerivedType(tag: DW_TAG_ptr_to_member_type, baseType: !1720, align: 64, flags: DIFlagArtificial | DIFlagObjectPointer, extraData: !1720)
!1816 = !DISubprogram(name: "==", linkageName: "_CNat10ComparableIG_EeqHG_", scope: !1720, file: !110, type: !1817, flags: DIFlagPrototyped, spFlags: 0)
!1817 = !DISubroutineType(types: !1818)
!1818 = !{!209, !1815, !1734}
!1819 = !DISubprogram(name: "<", linkageName: "_CNat10ComparableIG_EltHG_", scope: !1720, file: !110, type: !1817, flags: DIFlagPrototyped, spFlags: 0)
!1820 = !DISubprogram(name: ">", linkageName: "_CNat10ComparableIG_EgtHG_", scope: !1720, file: !110, type: !1817, flags: DIFlagPrototyped, spFlags: 0)
!1821 = !DISubprogram(name: "<=", linkageName: "_CNat10ComparableIG_EleHG_", scope: !1720, file: !110, type: !1817, flags: DIFlagPrototyped, spFlags: 0)
!1822 = !DISubprogram(name: ">=", linkageName: "_CNat10ComparableIG_EgeHG_", scope: !1720, file: !110, type: !1817, flags: DIFlagPrototyped, spFlags: 0)
!1823 = !DISubprogram(name: "compare", linkageName: "_CNat10ComparableIG_E7compareHWlEG_QlE", scope: !1720, file: !110, type: !1824, flags: DIFlagPrototyped, spFlags: 0)
!1824 = !DISubroutineType(types: !1825)
!1825 = !{!847, !1815, !1746}
!1826 = !DISubprogram(name: "==", linkageName: "_CNat10ComparableIG_EeqHWlEG_QlE", scope: !1720, file: !110, type: !1827, flags: DIFlagPrototyped, spFlags: 0)
!1827 = !DISubroutineType(types: !1828)
!1828 = !{!209, !1815, !1746}
!1829 = !DISubprogram(name: "<", linkageName: "_CNat10ComparableIG_EltHWlEG_QlE", scope: !1720, file: !110, type: !1827, flags: DIFlagPrototyped, spFlags: 0)
!1830 = !DISubprogram(name: ">", linkageName: "_CNat10ComparableIG_EgtHWlEG_QlE", scope: !1720, file: !110, type: !1827, flags: DIFlagPrototyped, spFlags: 0)
!1831 = !DISubprogram(name: "<=", linkageName: "_CNat10ComparableIG_EleHWlEG_QlE", scope: !1720, file: !110, type: !1827, flags: DIFlagPrototyped, spFlags: 0)
!1832 = !DISubprogram(name: ">=", linkageName: "_CNat10ComparableIG_EgeHWlEG_QlE", scope: !1720, file: !110, type: !1827, flags: DIFlagPrototyped, spFlags: 0)
!1833 = !DISubprogram(name: "$GetGenericDef", linkageName: "$GetGenericDef", scope: !1720, file: !100, type: !1834, flags: DIFlagPrototyped, spFlags: 0)
!1834 = !DISubroutineType(types: !1835)
!1835 = !{!1720}
!1836 = !DIDerivedType(tag: DW_TAG_inheritance, scope: !1505, baseType: !1532, extraData: i32 0)
!1837 = !DIDerivedType(tag: DW_TAG_inheritance, scope: !1505, baseType: !1513, extraData: i32 0)
!1838 = !DIDerivedType(tag: DW_TAG_member, name: "end", scope: !1469, file: !1429, line: 14, baseType: !1505, size: 64, offset: 128)
!1839 = !DIDerivedType(tag: DW_TAG_member, name: "step", scope: !1469, file: !1429, line: 15, baseType: !172, size: 64, offset: 192)
!1840 = !DIDerivedType(tag: DW_TAG_member, name: "hasStart", scope: !1469, file: !1429, line: 16, baseType: !209, size: 8, offset: 200)
!1841 = !DIDerivedType(tag: DW_TAG_member, name: "hasEnd", scope: !1469, file: !1429, line: 17, baseType: !209, size: 8, offset: 208)
!1842 = !DIDerivedType(tag: DW_TAG_member, name: "isClosed", scope: !1469, file: !1429, line: 18, baseType: !209, size: 8, offset: 216)
!1843 = !DISubprogram(name: "$GetGenericDef", linkageName: "$GetGenericDef", scope: !1469, file: !100, type: !1844, flags: DIFlagPrototyped, spFlags: 0)
!1844 = !DISubroutineType(types: !1845)
!1845 = !{!1846}
!1846 = distinct !DICompositeType(tag: DW_TAG_structure_type, name: "Range<$G_T>", scope: !193, file: !1429, line: 12, size: 448, elements: !1847, identifier: "Struct-_CNat5RangeIG_E<Generic-_CNat5RangeIG_E1TE>")
!1847 = !{!1848, !1875, !1876, !1877, !1878, !1879, !1880, !1881, !1882, !1883, !1884, !1885}
!1848 = !DIDerivedType(tag: DW_TAG_inheritance, scope: !1846, baseType: !1849, extraData: i32 0)
!1849 = !DIDerivedType(tag: DW_TAG_typedef, name: "Iterable<$G_T>", file: !233, baseType: !1850)
!1850 = distinct !DICompositeType(tag: DW_TAG_class_type, name: "Interface$Iterable<$G_T>", scope: !193, file: !233, line: 14, size: 64, flags: DIFlagTypePassByReference, elements: !1851, identifier: "Class-_CNat8IterableIG_E<Generic-_CNat5RangeIG_E1TE>")
!1851 = !{!1852, !1860, !1867, !1874}
!1852 = !DISubprogram(name: "iterator", linkageName: "_CNat8IterableIG_E8iteratorHv", scope: !1850, file: !233, type: !1853, virtualIndex: 0, flags: DIFlagPrototyped, spFlags: DISPFlagPureVirtual)
!1853 = !DISubroutineType(types: !1854)
!1854 = !{!1855, !1859}
!1855 = distinct !DICompositeType(tag: DW_TAG_class_type, name: "Iterator<$G_T>", scope: !193, file: !233, line: 31, size: 64, flags: DIFlagTypePassByReference, elements: !1856, identifier: "Class-_CNat8IteratorIG_E<Generic-_CNat5RangeIG_E1TE>")
!1856 = !{!1857, !1858}
!1857 = !DIDerivedType(tag: DW_TAG_inheritance, scope: !1855, baseType: !188, extraData: i32 0)
!1858 = !DIDerivedType(tag: DW_TAG_inheritance, scope: !1855, baseType: !1850, extraData: i32 0)
!1859 = !DIDerivedType(tag: DW_TAG_ptr_to_member_type, baseType: !1850, align: 64, flags: DIFlagArtificial | DIFlagObjectPointer, extraData: !1850)
!1860 = !DISubprogram(name: "iterator", linkageName: "_CNat8IterableIG_E8iteratorHWLEv", scope: !1850, file: !233, type: !1861, flags: DIFlagPrototyped, spFlags: 0)
!1861 = !DISubroutineType(types: !1862)
!1862 = !{!1863, !1859}
!1863 = distinct !DICompositeType(tag: DW_TAG_class_type, name: "Iterator<$G_T>", scope: !193, file: !233, line: 31, size: 64, flags: DIFlagTypePassByReference, elements: !1864, identifier: "Class-_CNat8IteratorIG_E<Generic-_CNat5RangeIG_E1TE> @local!")
!1864 = !{!1865, !1866}
!1865 = !DIDerivedType(tag: DW_TAG_inheritance, scope: !1863, baseType: !188, extraData: i32 0)
!1866 = !DIDerivedType(tag: DW_TAG_inheritance, scope: !1863, baseType: !1850, extraData: i32 0)
!1867 = !DISubprogram(name: "iterator", linkageName: "_CNat8IterableIG_E8iteratorHWlEv", scope: !1850, file: !233, type: !1868, flags: DIFlagPrototyped, spFlags: 0)
!1868 = !DISubroutineType(types: !1869)
!1869 = !{!1870, !1859}
!1870 = distinct !DICompositeType(tag: DW_TAG_class_type, name: "Iterator<$G_T>", scope: !193, file: !233, line: 31, size: 64, flags: DIFlagTypePassByReference, elements: !1871, identifier: "Class-_CNat8IteratorIG_E<Generic-_CNat5RangeIG_E1TE> @local?")
!1871 = !{!1872, !1873}
!1872 = !DIDerivedType(tag: DW_TAG_inheritance, scope: !1870, baseType: !188, extraData: i32 0)
!1873 = !DIDerivedType(tag: DW_TAG_inheritance, scope: !1870, baseType: !1850, extraData: i32 0)
!1874 = !DISubprogram(name: "$GetGenericDef", linkageName: "$GetGenericDef", scope: !1850, file: !100, type: !302, flags: DIFlagPrototyped, spFlags: 0)
!1875 = !DIDerivedType(tag: DW_TAG_inheritance, scope: !1846, baseType: !1459, extraData: i32 0)
!1876 = !DIDerivedType(tag: DW_TAG_inheritance, scope: !1846, baseType: !756, extraData: i32 0)
!1877 = !DIDerivedType(tag: DW_TAG_inheritance, scope: !1846, baseType: !1501, extraData: i32 0)
!1878 = !DIDerivedType(tag: DW_TAG_member, name: "$ti", scope: !1846, file: !1429, baseType: !369, size: 64)
!1879 = !DIDerivedType(tag: DW_TAG_member, name: "start", scope: !1846, file: !1429, line: 13, baseType: !1505, size: 64, offset: 64)
!1880 = !DIDerivedType(tag: DW_TAG_member, name: "end", scope: !1846, file: !1429, line: 14, baseType: !1505, size: 64, offset: 128)
!1881 = !DIDerivedType(tag: DW_TAG_member, name: "step", scope: !1846, file: !1429, line: 15, baseType: !172, size: 64, offset: 192)
!1882 = !DIDerivedType(tag: DW_TAG_member, name: "hasStart", scope: !1846, file: !1429, line: 16, baseType: !209, size: 8, offset: 200)
!1883 = !DIDerivedType(tag: DW_TAG_member, name: "hasEnd", scope: !1846, file: !1429, line: 17, baseType: !209, size: 8, offset: 208)
!1884 = !DIDerivedType(tag: DW_TAG_member, name: "isClosed", scope: !1846, file: !1429, line: 18, baseType: !209, size: 8, offset: 216)
!1885 = !DISubprogram(name: "$GetGenericDef", linkageName: "$GetGenericDef", scope: !1846, file: !100, type: !1844, flags: DIFlagPrototyped, spFlags: 0)
!1886 = !DISubprogram(name: "==", linkageName: "_CNat5EqualIG_EeqHWLEG_QLE", scope: !1463, file: !199, type: !1887, flags: DIFlagPrototyped, spFlags: 0)
!1887 = !DISubroutineType(types: !1888)
!1888 = !{!209, !1468, !1889}
!1889 = distinct !DICompositeType(tag: DW_TAG_structure_type, name: "Range<$G_T>", scope: !193, file: !1429, line: 12, size: 448, elements: !1890, identifier: "Struct-_CNat5RangeIG_E<Generic-_CNatXRNat5RangeIG_EUequatable$K_1TE> @local!")
!1890 = !{!1891, !1892, !1893, !1894, !1895, !1896, !1897, !1898, !1899, !1900, !1901, !1902}
!1891 = !DIDerivedType(tag: DW_TAG_inheritance, scope: !1889, baseType: !1472, extraData: i32 0)
!1892 = !DIDerivedType(tag: DW_TAG_inheritance, scope: !1889, baseType: !1459, extraData: i32 0)
!1893 = !DIDerivedType(tag: DW_TAG_inheritance, scope: !1889, baseType: !756, extraData: i32 0)
!1894 = !DIDerivedType(tag: DW_TAG_inheritance, scope: !1889, baseType: !1501, extraData: i32 0)
!1895 = !DIDerivedType(tag: DW_TAG_member, name: "$ti", scope: !1889, file: !1429, baseType: !369, size: 64)
!1896 = !DIDerivedType(tag: DW_TAG_member, name: "start", scope: !1889, file: !1429, line: 13, baseType: !1505, size: 64, offset: 64)
!1897 = !DIDerivedType(tag: DW_TAG_member, name: "end", scope: !1889, file: !1429, line: 14, baseType: !1505, size: 64, offset: 128)
!1898 = !DIDerivedType(tag: DW_TAG_member, name: "step", scope: !1889, file: !1429, line: 15, baseType: !172, size: 64, offset: 192)
!1899 = !DIDerivedType(tag: DW_TAG_member, name: "hasStart", scope: !1889, file: !1429, line: 16, baseType: !209, size: 8, offset: 200)
!1900 = !DIDerivedType(tag: DW_TAG_member, name: "hasEnd", scope: !1889, file: !1429, line: 17, baseType: !209, size: 8, offset: 208)
!1901 = !DIDerivedType(tag: DW_TAG_member, name: "isClosed", scope: !1889, file: !1429, line: 18, baseType: !209, size: 8, offset: 216)
!1902 = !DISubprogram(name: "$GetGenericDef", linkageName: "$GetGenericDef", scope: !1889, file: !100, type: !1844, flags: DIFlagPrototyped, spFlags: 0)
!1903 = !DISubprogram(name: "==", linkageName: "_CNat5EqualIG_EeqHWlEG_QlE", scope: !1463, file: !199, type: !1904, flags: DIFlagPrototyped, spFlags: 0)
!1904 = !DISubroutineType(types: !1905)
!1905 = !{!209, !1468, !1906}
!1906 = distinct !DICompositeType(tag: DW_TAG_structure_type, name: "Range<$G_T>", scope: !193, file: !1429, line: 12, size: 448, elements: !1907, identifier: "Struct-_CNat5RangeIG_E<Generic-_CNatXRNat5RangeIG_EUequatable$K_1TE> @local?")
!1907 = !{!1908, !1909, !1910, !1911, !1912, !1913, !1914, !1915, !1916, !1917, !1918, !1919}
!1908 = !DIDerivedType(tag: DW_TAG_inheritance, scope: !1906, baseType: !1472, extraData: i32 0)
!1909 = !DIDerivedType(tag: DW_TAG_inheritance, scope: !1906, baseType: !1459, extraData: i32 0)
!1910 = !DIDerivedType(tag: DW_TAG_inheritance, scope: !1906, baseType: !756, extraData: i32 0)
!1911 = !DIDerivedType(tag: DW_TAG_inheritance, scope: !1906, baseType: !1501, extraData: i32 0)
!1912 = !DIDerivedType(tag: DW_TAG_member, name: "$ti", scope: !1906, file: !1429, baseType: !369, size: 64)
!1913 = !DIDerivedType(tag: DW_TAG_member, name: "start", scope: !1906, file: !1429, line: 13, baseType: !1505, size: 64, offset: 64)
!1914 = !DIDerivedType(tag: DW_TAG_member, name: "end", scope: !1906, file: !1429, line: 14, baseType: !1505, size: 64, offset: 128)
!1915 = !DIDerivedType(tag: DW_TAG_member, name: "step", scope: !1906, file: !1429, line: 15, baseType: !172, size: 64, offset: 192)
!1916 = !DIDerivedType(tag: DW_TAG_member, name: "hasStart", scope: !1906, file: !1429, line: 16, baseType: !209, size: 8, offset: 200)
!1917 = !DIDerivedType(tag: DW_TAG_member, name: "hasEnd", scope: !1906, file: !1429, line: 17, baseType: !209, size: 8, offset: 208)
!1918 = !DIDerivedType(tag: DW_TAG_member, name: "isClosed", scope: !1906, file: !1429, line: 18, baseType: !209, size: 8, offset: 216)
!1919 = !DISubprogram(name: "$GetGenericDef", linkageName: "$GetGenericDef", scope: !1906, file: !100, type: !1844, flags: DIFlagPrototyped, spFlags: 0)
!1920 = !DISubprogram(name: "$GetGenericDef", linkageName: "$GetGenericDef", scope: !1463, file: !100, type: !412, flags: DIFlagPrototyped, spFlags: 0)
!1921 = !DIDerivedType(tag: DW_TAG_inheritance, scope: !1459, baseType: !1922, extraData: i32 0)
!1922 = !DIDerivedType(tag: DW_TAG_typedef, name: "NotEqual<std.core::Range<$G_T>>", file: !199, baseType: !1923)
!1923 = distinct !DICompositeType(tag: DW_TAG_class_type, name: "Interface$NotEqual<std.core::Range<$G_T>>", scope: !193, file: !199, line: 25, size: 64, flags: DIFlagTypePassByReference, elements: !1924, identifier: "Class-_CNat8NotEqualIG_E<Struct-_CNat5RangeIG_E<Generic-_CNatXRNat5RangeIG_EUequatable$K_1TE>>")
!1924 = !{!1925, !1929, !1932, !1935}
!1925 = !DISubprogram(name: "!=", linkageName: "_CNat8NotEqualIG_EneHG_", scope: !1923, file: !199, type: !1926, virtualIndex: 0, flags: DIFlagPrototyped, spFlags: DISPFlagPureVirtual)
!1926 = !DISubroutineType(types: !1927)
!1927 = !{!209, !1928, !1469}
!1928 = !DIDerivedType(tag: DW_TAG_ptr_to_member_type, baseType: !1923, align: 64, flags: DIFlagArtificial | DIFlagObjectPointer, extraData: !1923)
!1929 = !DISubprogram(name: "!=", linkageName: "_CNat8NotEqualIG_EneHWLEG_QLE", scope: !1923, file: !199, type: !1930, flags: DIFlagPrototyped, spFlags: 0)
!1930 = !DISubroutineType(types: !1931)
!1931 = !{!209, !1928, !1889}
!1932 = !DISubprogram(name: "!=", linkageName: "_CNat8NotEqualIG_EneHWlEG_QlE", scope: !1923, file: !199, type: !1933, flags: DIFlagPrototyped, spFlags: 0)
!1933 = !DISubroutineType(types: !1934)
!1934 = !{!209, !1928, !1906}
!1935 = !DISubprogram(name: "$GetGenericDef", linkageName: "$GetGenericDef", scope: !1923, file: !100, type: !454, flags: DIFlagPrototyped, spFlags: 0)
!1936 = !DISubprogram(name: "!=", linkageName: "_CNat9EquatableIG_EneHG_", scope: !1459, file: !199, type: !1937, flags: DIFlagPrototyped, spFlags: 0)
!1937 = !DISubroutineType(types: !1938)
!1938 = !{!209, !1939, !1469}
!1939 = !DIDerivedType(tag: DW_TAG_ptr_to_member_type, baseType: !1459, align: 64, flags: DIFlagArtificial | DIFlagObjectPointer, extraData: !1459)
!1940 = !DISubprogram(name: "!=", linkageName: "_CNat9EquatableIG_EneHWLEG_QLE", scope: !1459, file: !199, type: !1941, flags: DIFlagPrototyped, spFlags: 0)
!1941 = !DISubroutineType(types: !1942)
!1942 = !{!209, !1939, !1889}
!1943 = !DISubprogram(name: "!=", linkageName: "_CNat9EquatableIG_EneHWlEG_QlE", scope: !1459, file: !199, type: !1944, flags: DIFlagPrototyped, spFlags: 0)
!1944 = !DISubroutineType(types: !1945)
!1945 = !{!209, !1939, !1906}
!1946 = !DISubprogram(name: "$GetGenericDef", linkageName: "$GetGenericDef", scope: !1459, file: !100, type: !492, flags: DIFlagPrototyped, spFlags: 0)
!1947 = !DIDerivedType(tag: DW_TAG_inheritance, scope: !1428, baseType: !756, extraData: i32 0)
!1948 = !DIDerivedType(tag: DW_TAG_inheritance, scope: !1428, baseType: !1501, extraData: i32 0)
!1949 = !DIDerivedType(tag: DW_TAG_member, name: "start", scope: !1428, file: !1429, line: 1, baseType: !371, size: 64, align: 8)
!1950 = !DIDerivedType(tag: DW_TAG_member, name: "end", scope: !1428, file: !1429, line: 1, baseType: !371, size: 64, align: 8, offset: 64)
!1951 = !DIDerivedType(tag: DW_TAG_member, name: "step", scope: !1428, file: !1429, line: 1, baseType: !371, size: 64, align: 8, offset: 128)
!1952 = !DIDerivedType(tag: DW_TAG_member, name: "hasStart", scope: !1428, file: !1429, line: 1, baseType: !1953, size: 1, align: 8, offset: 192)
!1953 = !DIDerivedType(tag: DW_TAG_const_type, baseType: !209)
!1954 = !DIDerivedType(tag: DW_TAG_member, name: "hasEnd", scope: !1428, file: !1429, line: 1, baseType: !1953, size: 1, align: 8, offset: 200)
!1955 = !DIDerivedType(tag: DW_TAG_member, name: "isClosed", scope: !1428, file: !1429, line: 1, baseType: !1953, size: 1, align: 8, offset: 208)
!1956 = !DISubprogram(name: "normalize", linkageName: "_CNat5ArrayIlE9normalizeHRNat5RangeIlE", scope: !1376, file: !269, line: 666, type: !1422, scopeLine: 666, flags: DIFlagPrototyped, spFlags: 0)
!1957 = !{!1958, !1959, !1960, !1962, !1963}
!1958 = !DILocalVariable(name: "$G_0", scope: !1421, file: !100, type: !1394, flags: DIFlagArtificial)
!1959 = !DILocalVariable(name: "this", arg: 1, scope: !1421, file: !136, type: !1200, flags: DIFlagArtificial | DIFlagObjectPointer)
!1960 = !DILocalVariable(name: "range", arg: 2, scope: !1421, file: !269, line: 666, type: !1961)
!1961 = !DIDerivedType(tag: DW_TAG_const_type, baseType: !1428)
!1962 = !DILocalVariable(name: "start", scope: !1421, file: !269, line: 667, type: !172)
!1963 = !DILocalVariable(name: "end", scope: !1421, file: !269, line: 672, type: !172)
!1964 = !{i32 1, %"record.std.core:Array<T>" undef, i32 2, %"record.std.core:Range<Int64>" undef}
!1965 = !DILocation(line: 0, scope: !1421)
!1966 = !DILocation(line: 666, column: 34, scope: !1421)
!1967 = !DILocation(line: 0, scope: !1421, isImplicitCode: true)
!1968 = !DILocation(line: 667, column: 9, scope: !1421)
!1969 = !DILocation(line: 667, column: 25, scope: !1421)
!1970 = !DILocation(line: 667, column: 21, scope: !1421)
!1971 = !DILocation(line: 668, column: 13, scope: !1421)
!1972 = !DILocation(line: 672, column: 9, scope: !1421)
!1973 = !DILocation(line: 672, column: 23, scope: !1421)
!1974 = !DILocation(line: 672, column: 19, scope: !1421)
!1975 = !DILocation(line: 673, column: 13, scope: !1421)
!1976 = !DILocation(line: 677, column: 13, scope: !1421)
!1977 = !DILocation(line: 677, column: 31, scope: !1421)
!1978 = !DILocation(line: 677, column: 9, scope: !1421)
!1979 = !DILocation(line: 678, column: 24, scope: !1421)
!1980 = !DILocation(line: 678, column: 20, scope: !1421)
!1981 = !DILocation(line: 678, column: 13, scope: !1421)
!1982 = !DILocation(line: 684, column: 17, scope: !1421)
!1983 = !DILocation(line: 684, column: 24, scope: !1421)
!1984 = !DILocation(line: 684, column: 16, scope: !1421)
!1985 = !{%"Tuple<Int64,Int64>" undef}
!1986 = !DILocation(line: 675, column: 13, scope: !1421)
!1987 = distinct !DISubprogram(name: "last", linkageName: "_CNat5RangeIlE4lastHv", scope: !1846, file: !1429, line: 61, type: !1988, scopeLine: 61, flags: DIFlagPrototyped, spFlags: DISPFlagDefinition, unit: !99, declaration: !1990, retainedNodes: !1991)
!1988 = !DISubroutineType(types: !1989)
!1989 = !{!172, !1428}
!1990 = !DISubprogram(name: "last", linkageName: "_CNat5RangeIlE4lastHv", scope: !1846, file: !1429, line: 61, type: !1988, scopeLine: 61, flags: DIFlagPrototyped, spFlags: 0)
!1991 = !{!1992, !1993, !1994, !1995, !1996, !1997, !1999}
!1992 = !DILocalVariable(name: "$G_0", scope: !1987, file: !100, type: !1394, flags: DIFlagArtificial)
!1993 = !DILocalVariable(name: "this", arg: 1, scope: !1987, file: !136, type: !1961, flags: DIFlagArtificial | DIFlagObjectPointer)
!1994 = !DILocalVariable(name: "lower", scope: !1987, file: !1429, line: 63, type: !371)
!1995 = !DILocalVariable(name: "upper", scope: !1987, file: !1429, line: 63, type: !371)
!1996 = !DILocalVariable(name: "absStep", scope: !1987, file: !1429, line: 63, type: !371)
!1997 = !DILocalVariable(name: "gap", scope: !1987, file: !1429, line: 68, type: !1998)
!1998 = !DIDerivedType(tag: DW_TAG_const_type, baseType: !156)
!1999 = !DILocalVariable(name: "rem", scope: !1987, file: !1429, line: 69, type: !371)
!2000 = !{i32 0, %"record.std.core:Range<Int64>" undef}
!2001 = !DILocation(line: 0, scope: !1987)
!2002 = !DILocation(line: 0, scope: !1987, isImplicitCode: true)
!2003 = !DILocation(line: 62, column: 13, scope: !1987)
!2004 = !DILocation(line: 62, column: 26, scope: !1987)
!2005 = !DILocation(line: 62, column: 9, scope: !1987)
!2006 = !DILocation(line: 63, column: 47, scope: !1987)
!2007 = !DILocation(line: 63, column: 43, scope: !1987)
!2008 = !DILocation(line: 64, column: 18, scope: !1987)
!2009 = !DILocation(line: 64, column: 25, scope: !1987)
!2010 = !DILocation(line: 64, column: 30, scope: !1987)
!2011 = !DILocation(line: 64, column: 17, scope: !1987)
!2012 = !{%"Tuple<Int64,Int64,Int64>" undef}
!2013 = !DILocation(line: 63, column: 18, scope: !1987)
!2014 = !DILocation(line: 63, column: 25, scope: !1987)
!2015 = !DILocation(line: 63, column: 32, scope: !1987)
!2016 = !DILocation(line: 68, column: 13, scope: !1987)
!2017 = !DILocation(line: 68, column: 30, scope: !1987)
!2018 = !DILocation(line: 68, column: 49, scope: !1987)
!2019 = !DILocation(line: 69, column: 13, scope: !1987)
!2020 = !DILocation(line: 69, column: 29, scope: !1987)
!2021 = !DILocation(line: 69, column: 42, scope: !1987)
!2022 = !DILocation(line: 70, column: 17, scope: !1987)
!2023 = !DILocation(line: 70, column: 13, scope: !1987)
!2024 = !DILocation(line: 71, column: 21, scope: !1987)
!2025 = !DILocation(line: 71, column: 17, scope: !1987)
!2026 = !DILocation(line: 72, column: 28, scope: !1987)
!2027 = !DILocation(line: 72, column: 38, scope: !1987)
!2028 = !DILocation(line: 72, column: 37, scope: !1987)
!2029 = !DILocation(line: 74, column: 28, scope: !1987)
!2030 = !DILocation(line: 74, column: 37, scope: !1987)
!2031 = !DILocation(line: 78, column: 13, scope: !1987)
!2032 = !DILocation(line: 78, column: 9, scope: !1987)
!2033 = !DILocation(line: 79, column: 13, scope: !1987)
!2034 = !DILocation(line: 81, column: 13, scope: !1987)
!2035 = !DILocation(line: 81, column: 23, scope: !1987)
!2036 = !DILocation(line: 81, column: 22, scope: !1987)
!2037 = !DILocation(line: 66, column: 18, scope: !1987)
!2038 = !DILocation(line: 66, column: 23, scope: !1987)
!2039 = !DILocation(line: 66, column: 31, scope: !1987)
!2040 = !DILocation(line: 66, column: 30, scope: !1987)
!2041 = !DILocation(line: 66, column: 17, scope: !1987)
!2042 = distinct !DISubprogram(name: "init", linkageName: "_CNat5RangeIlE6<init>Hlllbbb", scope: !1846, file: !1429, line: 24, type: !2043, scopeLine: 24, flags: DIFlagPrototyped, spFlags: DISPFlagDefinition, unit: !99, declaration: !2045, retainedNodes: !2046)
!2043 = !DISubroutineType(types: !2044)
!2044 = !{!139, !1428, !172, !172, !172, !209, !209, !209}
!2045 = !DISubprogram(name: "init", linkageName: "_CNat5RangeIlE6<init>Hlllbbb", scope: !1846, file: !1429, line: 24, type: !2043, scopeLine: 24, flags: DIFlagPrototyped, spFlags: 0)
!2046 = !{!2047, !2048, !2049, !2050, !2051, !2052, !2053, !2054}
!2047 = !DILocalVariable(name: "$G_0", scope: !2042, file: !100, type: !1394, flags: DIFlagArtificial)
!2048 = !DILocalVariable(name: "this", arg: 1, scope: !2042, file: !136, type: !1961, flags: DIFlagArtificial | DIFlagObjectPointer)
!2049 = !DILocalVariable(name: "start", arg: 2, scope: !2042, file: !1429, line: 24, type: !371)
!2050 = !DILocalVariable(name: "end", arg: 3, scope: !2042, file: !1429, line: 24, type: !371)
!2051 = !DILocalVariable(name: "step", arg: 4, scope: !2042, file: !1429, line: 24, type: !371)
!2052 = !DILocalVariable(name: "hasStart", arg: 5, scope: !2042, file: !1429, line: 24, type: !1953)
!2053 = !DILocalVariable(name: "hasEnd", arg: 6, scope: !2042, file: !1429, line: 24, type: !1953)
!2054 = !DILocalVariable(name: "isClosed", arg: 7, scope: !2042, file: !1429, line: 24, type: !1953)
!2055 = !DILocation(line: 0, scope: !2042)
!2056 = !DILocation(line: 0, scope: !2042, isImplicitCode: true)
!2057 = !DILocation(line: 24, column: 23, scope: !2042)
!2058 = !DILocation(line: 24, column: 33, scope: !2042)
!2059 = !DILocation(line: 24, column: 41, scope: !2042)
!2060 = !DILocation(line: 24, column: 54, scope: !2042)
!2061 = !DILocation(line: 24, column: 70, scope: !2042)
!2062 = !DILocation(line: 24, column: 84, scope: !2042)
!2063 = !DILocation(line: 25, column: 13, scope: !2042)
!2064 = !DILocation(line: 25, column: 9, scope: !2042)
!2065 = !DILocation(line: 26, column: 44, scope: !2042)
!2066 = !DILocation(line: 26, column: 19, scope: !2042)
!2067 = !DILocation(line: 26, column: 13, scope: !2042)
!2068 = !DILocation(line: 28, column: 9, scope: !2042)
!2069 = !DILocation(line: 29, column: 9, scope: !2042)
!2070 = !DILocation(line: 30, column: 9, scope: !2042)
!2071 = !DILocation(line: 31, column: 9, scope: !2042)
!2072 = !DILocation(line: 32, column: 9, scope: !2042)
!2073 = !DILocation(line: 33, column: 9, scope: !2042)
!2074 = distinct !DISubprogram(name: "isEmpty", linkageName: "_CNat5RangeIlE7isEmptyHv", scope: !1846, file: !1429, line: 41, type: !2075, scopeLine: 41, flags: DIFlagPrototyped, spFlags: DISPFlagDefinition, unit: !99, declaration: !2077, retainedNodes: !2078)
!2075 = !DISubroutineType(types: !2076)
!2076 = !{!209, !1428}
!2077 = !DISubprogram(name: "isEmpty", linkageName: "_CNat5RangeIlE7isEmptyHv", scope: !1846, file: !1429, line: 41, type: !2075, scopeLine: 41, flags: DIFlagPrototyped, spFlags: 0)
!2078 = !{!2079, !2080}
!2079 = !DILocalVariable(name: "$G_0", scope: !2074, file: !100, type: !1394, flags: DIFlagArtificial)
!2080 = !DILocalVariable(name: "this", arg: 1, scope: !2074, file: !136, type: !1961, flags: DIFlagArtificial | DIFlagObjectPointer)
!2081 = !DILocation(line: 0, scope: !2074)
!2082 = !DILocation(line: 0, scope: !2074, isImplicitCode: true)
!2083 = !DILocation(line: 42, column: 13, scope: !2074)
!2084 = !DILocation(line: 42, column: 9, scope: !2074)
!2085 = !DILocation(line: 43, column: 17, scope: !2074)
!2086 = !DILocation(line: 43, column: 13, scope: !2074)
!2087 = !DILocation(line: 44, column: 24, scope: !2074)
!2088 = !DILocation(line: 44, column: 32, scope: !2074)
!2089 = !DILocation(line: 46, column: 20, scope: !2074)
!2090 = !DILocation(line: 46, column: 28, scope: !2074)
!2091 = !DILocation(line: 48, column: 17, scope: !2074)
!2092 = !DILocation(line: 48, column: 13, scope: !2074)
!2093 = !DILocation(line: 49, column: 24, scope: !2074)
!2094 = !DILocation(line: 49, column: 33, scope: !2074)
!2095 = !DILocation(line: 51, column: 20, scope: !2074)
!2096 = !DILocation(line: 51, column: 29, scope: !2074)
!2097 = distinct !DISubprogram(name: "$mainInvoke", linkageName: "user.main", scope: !104, file: !136, type: !1193, flags: DIFlagPrototyped, spFlags: DISPFlagDefinition, unit: !99)
!2098 = !DILocation(line: 0, scope: !2097, isImplicitCode: true)
