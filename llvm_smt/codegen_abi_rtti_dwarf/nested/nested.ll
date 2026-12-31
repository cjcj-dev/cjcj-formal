; ModuleID = 'nested.bc'
source_filename = "0-default"
target datalayout = "e-m:e-p270:32:32-p271:32:32-p272:64:64-i64:64-i128:128-f80:128-n8:16:32:64-S128"
target triple = "x86_64-unknown-linux-gnu"

%TypeInfo = type { ptr, i8, i8, i16, i32, ptr, i32, i8, i8, i16, ptr, ptr, ptr, ptr, ptr, ptr, ptr, ptr }
%"record.default:Aligned" = type { i8, [15 x i8] }
%"record.default:Wrapped" = type { i8, { %"record.default:Aligned", [0 x <16 x i8>] } }
%"record.std.core:String" = type { ptr addrspace(1), i32, i32 }
%Unit.Type = type {}
%"ObjLayout.std.core:OutOfMemoryError" = type { %"record.std.core:String", ptr addrspace(1), %"record.std.core:Array<T>" }
%"record.std.core:Array<T>" = type { ptr addrspace(1), i64, i64 }
%"ObjLayout.std.core:Error" = type { %"record.std.core:String", ptr addrspace(1), %"record.std.core:Array<T>" }
%"ObjLayout.std.core:Exception" = type { %"record.std.core:String", ptr addrspace(1), %"record.std.core:Array<T>", ptr addrspace(1) }
%ArrayLayout.UInt8 = type { %ArrayBase, [0 x i8] }
%ArrayBase = type { i64 }
%UInt8.Type = type { i8 }
%TypeTemplate = type { ptr, i8, i8, i16, i16, ptr, ptr, ptr, ptr, ptr, i16 }
%struct.macro.reset.v2 = type { ptr, ptr }

$Unit.Val = comdat any

$"RawArray<UInt8>.ti" = comdat any

@"default:Aligned.ti" = global %TypeInfo { ptr @"default:Aligned.name", i8 22, i8 0, i16 1, i32 16, ptr null, i32 0, i8 16, i8 0, i16 -32768, ptr @"default:Aligned.ti.offsets", ptr null, ptr null, ptr @"default:Aligned.ti.fields", ptr null, ptr null, ptr null, ptr null }, !RelatedType !0, !Reflection !1 #0
@"default:Wrapped.ti" = global %TypeInfo { ptr @"default:Wrapped.name", i8 22, i8 0, i16 2, i32 32, ptr null, i32 0, i8 16, i8 0, i16 -32768, ptr @"default:Wrapped.ti.offsets", ptr null, ptr null, ptr @"default:Wrapped.ti.fields", ptr null, ptr null, ptr null, ptr null }, !RelatedType !9, !Reflection !10 #0
@"$has_applied_pkg_init_func" = internal global i1 false, align 8, !GlobalVarType !16 #1
@has_invoked_pkg_init_literal = internal global i1 false, align 8, !GlobalVarType !16 #1
@"$const_cjstring.bLpAeXs62XK" = private constant %"record.std.core:String" { ptr addrspace(1) null, i32 0, i32 40 } #2
@.cjstring.backing = private global ptr addrspace(1) null #1
@"$const_cjstring.96VUqooSVCe" = private constant %"record.std.core:String" { ptr addrspace(1) null, i32 40, i32 43 } #2
@Unit.Val = weak_odr hidden global %Unit.Type undef, comdat #1
@cj.sdk.version = private global [27 x i8] c"1.2.0-alpha.20260721165458\00", align 1
@"std.core:OutOfMemoryError.ti" = external global %TypeInfo, !RelatedType !17 #3
@"$const_cjstring.eOeYIhisqu" = private constant %"record.std.core:String" { ptr addrspace(1) null, i32 83, i32 26 } #2
@"$const_cjstring.5CeEPuGykeB" = private constant %"record.std.core:String" { ptr addrspace(1) null, i32 109, i32 17 } #2
@"std.core:Error.ti" = external global %TypeInfo, !RelatedType !18 #0
@"std.core:Exception.ti" = external global %TypeInfo, !RelatedType !19 #0
@.macro.reset.v2.failure = private unnamed_addr constant [61 x i8] c"reportResetFailureV1 status=-1; original details unavailable\00", align 1
@.macro.reset.v2.failure.1 = private unnamed_addr constant [61 x i8] c"reportResetFailureV1 status=-2; original details unavailable\00", align 1
@.macro.reset.v2.failure.2 = private unnamed_addr constant [61 x i8] c"reportResetFailureV1 status=-3; original details unavailable\00", align 1
@.macro.reset.v2.failure.3 = private unnamed_addr constant [61 x i8] c"reportResetFailureV1 status=-4; original details unavailable\00", align 1
@.macro.reset.v2.failure.4 = private unnamed_addr constant [61 x i8] c"reportResetFailureV1 status=-5; original details unavailable\00", align 1
@.macro.reset.v2.failure.5 = private unnamed_addr constant [99 x i8] c"reportResetFailureV1 returned a status outside its declared contract; original details unavailable\00", align 1
@.macro.reset.v2.failure.6 = private unnamed_addr constant [74 x i8] c"reportResetFailureV1 threw before returning; original details unavailable\00", align 1
@"$const_cjstring_data.dAEf2E5Y2bu" = private unnamed_addr constant [126 x i8] c"The result would be less than Int64.Min.The result would be greater than Int64.Max.An exception has occurred:    Out of memory"
@"RawArray<UInt8>.ti" = linkonce_odr hidden global %TypeInfo { ptr @"RawArray<UInt8>.name", i8 -126, i8 0, i16 0, i32 1, ptr null, i32 0, i8 1, i8 0, i16 -32768, ptr null, ptr @RawArray.tt, ptr null, ptr null, ptr @UInt8.ti, ptr null, ptr null, ptr null }, comdat, !RelatedType !20 #0
@"RawArray<UInt8>.name" = private unnamed_addr constant [16 x i8] c"RawArray<UInt8>\00", align 1 #4
@UInt8.ti = external global %TypeInfo, !RelatedType !21 #0
@RawArray.tt = external global %TypeTemplate
@"default:Wrapped.name" = private unnamed_addr constant [16 x i8] c"default:Wrapped\00", align 1 #4
@"default:Wrapped.ti.fields" = private unnamed_addr constant [2 x ptr] [ptr @UInt8.ti, ptr @"default:Aligned.ti"] #5
@"default:Wrapped.ti.offsets" = private constant [2 x i32] [i32 0, i32 16] #6
@"default:Aligned.name" = private unnamed_addr constant [16 x i8] c"default:Aligned\00", align 1 #4
@"default:Aligned.ti.fields" = private unnamed_addr constant [1 x ptr] [ptr @UInt8.ti] #5
@"default:Aligned.ti.offsets" = private constant [1 x i32] zeroinitializer #6
@Unit.ti = external global %TypeInfo, !RelatedType !22 #0
@StaticGenericTIs = private global [1 x ptr] [ptr @"RawArray<UInt8>.ti"] #7
@llvm.used = appending global [3 x ptr] [ptr @StaticGenericTIs, ptr @_CGP7defaultiiHv, ptr @cj.sdk.version], section "llvm.metadata"

; Function Attrs: minsize noinline optsize
define internal void @_CGP7defaultfiHv() #8 gc "cangjie" personality ptr @"__cj_personality_v0$" !dbg !33 {
bb0:
  call anyregcc void @llvm.cj.set.location(), !dbg !39
  call void @_CGPatiiHv(), !dbg !39
  ret void, !dbg !39
}

define private i32 @"__cj_personality_v0$"(...) {
entry:
  ret i32 0
}

; Function Attrs: minsize optsize
declare void @_CGPatiiHv() #9 gc "cangjie"

; Function Attrs: nounwind memory(inaccessiblemem: readwrite)
declare void @llvm.cj.set.location() #10

; Function Attrs: minsize noinline optsize
define internal void @_CGP7defaultflHv() #11 gc "cangjie" personality ptr @"__cj_personality_v0$" !dbg !40 {
bb0:
  call anyregcc void @llvm.cj.set.location(), !dbg !41
  call void @_CGPatilHv(), !dbg !41
  ret void, !dbg !41
}

; Function Attrs: minsize optsize
declare void @_CGPatilHv() #9 gc "cangjie"

; Function Attrs: minsize noinline optsize
define void @_CGP7defaultiiHv() #8 gc "cangjie" personality ptr @"__cj_personality_v0$" !dbg !42 {
bb0:
  call void @default.cjstring.materialize.0(), !dbg !43
  %0 = load i1, ptr @"$has_applied_pkg_init_func", align 8, !dbg !44
  br i1 %0, label %bb1, label %bb2, !dbg !44

bb1:                                              ; preds = %bb0
  ret void, !dbg !44

bb2:                                              ; preds = %bb0
  call void @_CGP7defaultilHv(), !dbg !43
  store i1 true, ptr @"$has_applied_pkg_init_func", align 8
  call anyregcc void @llvm.cj.set.location(), !dbg !44
  call void @_CGP7defaultfiHv(), !dbg !44
  call void @llvm.cj.pre.initialize.package(ptr null), !dbg !44
  ret void, !dbg !44
}

; Function Attrs: nounwind
declare void @llvm.cj.pre.initialize.package(ptr) #12

; Function Attrs: minsize noinline optsize
define hidden void @default.cjstring.materialize.0() #13 gc "cangjie" personality ptr @"__cj_personality_v0$" {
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
  %rawarray = invoke noalias ptr addrspace(1) @llvm.cj.malloc.array(ptr @"RawArray<UInt8>.ti", i64 126, i64 1)
          to label %normalDest unwind label %cache.unwind

normalDest:                                       ; preds = %cache.execute
  %obj.payload = getelementptr inbounds ptr, ptr addrspace(1) %rawarray, i32 1
  %arr.idx.get.gep = getelementptr inbounds %ArrayLayout.UInt8, ptr addrspace(1) %obj.payload, i32 0, i32 1, i64 0
  call void @llvm.memcpy.p1.p0.i64(ptr addrspace(1) align 1 %arr.idx.get.gep, ptr align 1 @"$const_cjstring_data.dAEf2E5Y2bu", i64 126, i1 false)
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
define void @_CGP7defaultilHv() #11 gc "cangjie" personality ptr @"__cj_personality_v0$" !dbg !45 {
bb0:
  call void @default.cjstring.materialize.0(), !dbg !46
  %0 = load i1, ptr @has_invoked_pkg_init_literal, align 8, !dbg !47
  br i1 %0, label %bb1, label %bb2, !dbg !47

bb1:                                              ; preds = %bb0
  ret void, !dbg !47

bb2:                                              ; preds = %bb0
  store i1 true, ptr @has_invoked_pkg_init_literal, align 8
  call anyregcc void @llvm.cj.set.location(), !dbg !47
  call void @_CGP7defaultflHv(), !dbg !47
  ret void, !dbg !47
}

; Function Attrs: noinline
define noundef i64 @"_CN7default6<main>Hv"() #14 gc "cangjie" personality ptr @"__cj_personality_v0$" !dbg !48 {
allocas:
  %alloca = alloca i64, align 8
  %w = alloca %"record.default:Wrapped", align 16
  call void @llvm.memset.p0.i64(ptr align 16 %w, i8 0, i64 32, i1 false)
  %alloca2 = alloca %"record.default:Wrapped", align 16
  call void @llvm.memset.p0.i64(ptr align 16 %alloca2, i8 0, i64 32, i1 false)
  %0 = alloca %"record.default:Wrapped", align 16
  %1 = alloca %"record.default:Wrapped", align 16
  call void @llvm.memset.p0.i64(ptr align 16 %1, i8 0, i64 32, i1 false)
  br label %bb0

bb0:                                              ; preds = %allocas
  br label %bb1, !dbg !66

bb1:                                              ; preds = %bb0
    #dbg_declare(ptr %w, !55, !DIExpression(), !67)
  br label %bb2, !dbg !66

bb2:                                              ; preds = %bb1
  %call.arg.cast = addrspacecast ptr %alloca2 to ptr addrspace(1), !dbg !68
  call anyregcc void @llvm.cj.set.location(), !dbg !68
  call void @"_CN7default7Wrapped6<init>Hv"(ptr addrspace(1) %call.arg.cast, ptr addrspace(1) null, ptr @"default:Wrapped.ti"), !dbg !68
  %typed.copy.src.field = getelementptr inbounds nuw %"record.default:Wrapped", ptr %alloca2, i32 0, i32 0, !dbg !68
  %typed.copy.dst.field = getelementptr inbounds nuw %"record.default:Wrapped", ptr %0, i32 0, i32 0, !dbg !68
  %typed.copy.leaf = load i8, ptr %typed.copy.src.field, align 16, !dbg !68
  store i8 %typed.copy.leaf, ptr %typed.copy.dst.field, align 16, !dbg !68
  %typed.copy.src.field3 = getelementptr inbounds nuw %"record.default:Wrapped", ptr %alloca2, i32 0, i32 1, !dbg !68
  %typed.copy.dst.field4 = getelementptr inbounds nuw %"record.default:Wrapped", ptr %0, i32 0, i32 1, !dbg !68
  %typed.copy.src.field5 = getelementptr inbounds nuw { %"record.default:Aligned", [0 x <16 x i8>] }, ptr %typed.copy.src.field3, i32 0, i32 0, !dbg !68
  %typed.copy.dst.field6 = getelementptr inbounds nuw { %"record.default:Aligned", [0 x <16 x i8>] }, ptr %typed.copy.dst.field4, i32 0, i32 0, !dbg !68
  %typed.copy.src.field7 = getelementptr inbounds nuw %"record.default:Aligned", ptr %typed.copy.src.field5, i32 0, i32 0, !dbg !68
  %typed.copy.dst.field8 = getelementptr inbounds nuw %"record.default:Aligned", ptr %typed.copy.dst.field6, i32 0, i32 0, !dbg !68
  %typed.copy.leaf9 = load i8, ptr %typed.copy.src.field7, align 16, !dbg !68
  store i8 %typed.copy.leaf9, ptr %typed.copy.dst.field8, align 16, !dbg !68
  %typed.copy.src.field10 = getelementptr inbounds nuw %"record.default:Aligned", ptr %typed.copy.src.field5, i32 0, i32 1, !dbg !68
  %typed.copy.dst.field11 = getelementptr inbounds nuw %"record.default:Aligned", ptr %typed.copy.dst.field6, i32 0, i32 1, !dbg !68
  call void @llvm.cj.copy.no.ref.struct.i64(ptr %typed.copy.dst.field11, ptr %typed.copy.src.field10, i64 15), !dbg !68, !AggType !69
  %typed.copy.src.field12 = getelementptr inbounds nuw { %"record.default:Aligned", [0 x <16 x i8>] }, ptr %typed.copy.src.field3, i32 0, i32 1, !dbg !68
  %typed.copy.dst.field13 = getelementptr inbounds nuw { %"record.default:Aligned", [0 x <16 x i8>] }, ptr %typed.copy.dst.field4, i32 0, i32 1, !dbg !68
  call void @nestedProbe(ptr noalias writable sret(%"record.default:Wrapped") align 16 %1, ptr byval(%"record.default:Wrapped") align 16 %0), !dbg !70
  call void @llvm.cj.copy.no.ref.struct.i64(ptr %w, ptr %1, i64 32), !dbg !67, !AggType !9
  %gep = getelementptr inbounds nuw %"record.default:Wrapped", ptr %w, i32 0, i32 1, !dbg !71
  %gep14 = getelementptr inbounds nuw %"record.default:Aligned", ptr %gep, i32 0, i32 0, !dbg !71
  %2 = load i8, ptr %gep14, align 16, !dbg !71
  br label %lower.bound.ok, !dbg !72

lower.bound.ok:                                   ; preds = %bb2
  %zextortrunc = zext i8 %2 to i64, !dbg !72
  %ui2i.upper = icmp ule i64 %zextortrunc, 9223372036854775807, !dbg !72
  br i1 %ui2i.upper, label %upper.bound.ok, label %upper.bound.overflow, !dbg !72, !prof !73

upper.bound.ok:                                   ; preds = %lower.bound.ok
  %zextortrunc15 = zext i8 %2 to i64, !dbg !72
  br label %overflow.throwing.end, !dbg !72

upper.bound.overflow:                             ; preds = %lower.bound.ok
  call void @"rt$CreateOverflowException_msg.cold.$const_cjstring.96VUqooSVCe"(), !dbg !72
  unreachable, !dbg !72

overflow.throwing.end:                            ; preds = %upper.bound.ok
  store i64 %zextortrunc15, ptr %alloca, align 8, !dbg !74
  %3 = load i64, ptr %alloca, align 8, !dbg !74
  ret i64 %3, !dbg !74
}

; Function Attrs: nocallback nofree nosync nounwind willreturn memory(argmem: write)
declare void @llvm.memset.p0.i64(ptr writeonly captures(none), i8, i64, i1 immarg) #15

define void @"_CN7default7Wrapped6<init>Hv"(ptr addrspace(1) noalias %this, ptr addrspace(1) %"$BP", ptr %outerTI) #16 gc "cangjie" personality ptr @"__cj_personality_v0$" !dbg !75 {
allocas:
  %this.debug = alloca ptr, align 8
  %alloca = alloca %"record.default:Aligned", align 16
  call void @llvm.memset.p0.i64(ptr align 16 %alloca, i8 0, i64 16, i1 false)
  %0 = alloca %"record.default:Aligned", align 16
  br label %bb0

bb0:                                              ; preds = %allocas
  %addrspacecast = addrspacecast ptr addrspace(1) %this to ptr, !dbg !80
  store ptr %addrspacecast, ptr %this.debug, align 8
    #dbg_declare(ptr %this.debug, !79, !DIExpression(DW_OP_deref), !81)
  %store.elem.addr = getelementptr inbounds nuw %"record.default:Wrapped", ptr addrspace(1) %this, i32 0, i32 0, !dbg !82
  store i8 1, ptr addrspace(1) %store.elem.addr, align 1, !dbg !82
  %call.arg.cast = addrspacecast ptr %alloca to ptr addrspace(1), !dbg !83
  call anyregcc void @llvm.cj.set.location(), !dbg !83
  call void @"_CN7default7Aligned6<init>Hv"(ptr addrspace(1) %call.arg.cast, ptr addrspace(1) null, ptr @"default:Aligned.ti"), !dbg !83
  %typed.copy.src.field = getelementptr inbounds nuw %"record.default:Aligned", ptr %alloca, i32 0, i32 0, !dbg !83
  %typed.copy.dst.field = getelementptr inbounds nuw %"record.default:Aligned", ptr %0, i32 0, i32 0, !dbg !83
  %typed.copy.leaf = load i8, ptr %typed.copy.src.field, align 16, !dbg !83
  store i8 %typed.copy.leaf, ptr %typed.copy.dst.field, align 16, !dbg !83
  %typed.copy.src.field1 = getelementptr inbounds nuw %"record.default:Aligned", ptr %alloca, i32 0, i32 1, !dbg !83
  %typed.copy.dst.field2 = getelementptr inbounds nuw %"record.default:Aligned", ptr %0, i32 0, i32 1, !dbg !83
  call void @llvm.cj.copy.no.ref.struct.i64(ptr %typed.copy.dst.field2, ptr %typed.copy.src.field1, i64 15), !dbg !83, !AggType !69
  %store.elem.addr3 = getelementptr inbounds nuw %"record.default:Wrapped", ptr addrspace(1) %this, i32 0, i32 1, !dbg !84
  %typed.copy.src.field4 = getelementptr inbounds nuw %"record.default:Aligned", ptr %0, i32 0, i32 0, !dbg !84
  %typed.copy.dst.field5 = getelementptr inbounds nuw %"record.default:Aligned", ptr addrspace(1) %store.elem.addr3, i32 0, i32 0, !dbg !84
  %typed.copy.leaf6 = load i8, ptr %typed.copy.src.field4, align 16, !dbg !84
  store i8 %typed.copy.leaf6, ptr addrspace(1) %typed.copy.dst.field5, align 1, !dbg !84
  %typed.copy.src.field7 = getelementptr inbounds nuw %"record.default:Aligned", ptr %0, i32 0, i32 1, !dbg !84
  %typed.copy.dst.field8 = getelementptr inbounds nuw %"record.default:Aligned", ptr addrspace(1) %store.elem.addr3, i32 0, i32 1, !dbg !84
  br label %typed.copy.body, !dbg !84

typed.copy.body:                                  ; preds = %typed.copy.body, %bb0
  %typed.copy.index = phi i64 [ 0, %bb0 ], [ %1, %typed.copy.body ], !dbg !84
  %typed.copy.src.element = getelementptr inbounds [15 x i8], ptr %typed.copy.src.field7, i32 0, i64 %typed.copy.index, !dbg !84
  %typed.copy.dst.element = getelementptr inbounds [15 x i8], ptr addrspace(1) %typed.copy.dst.field8, i32 0, i64 %typed.copy.index, !dbg !84
  %typed.copy.leaf9 = load i8, ptr %typed.copy.src.element, align 1, !dbg !84
  store i8 %typed.copy.leaf9, ptr addrspace(1) %typed.copy.dst.element, align 1, !dbg !84
  %1 = add i64 %typed.copy.index, 1, !dbg !84
  %2 = icmp ne i64 %1, 15, !dbg !84
  br i1 %2, label %typed.copy.body, label %typed.copy.end, !dbg !84

typed.copy.end:                                   ; preds = %typed.copy.body
  br label %bb1, !dbg !80

bb1:                                              ; preds = %typed.copy.end
  ret void, !dbg !85
}

; Function Attrs: nounwind memory(argmem: readwrite)
declare void @llvm.cj.copy.no.ref.struct.i64(ptr writeonly captures(none), ptr readonly captures(none), i64) #17

declare void @nestedProbe(ptr noalias writable sret(%"record.default:Wrapped") align 16, ptr byval(%"record.default:Wrapped") align 16) #18

; Function Attrs: cold minsize noinline noreturn optsize
define internal void @"rt$CreateOverflowException_msg.cold.$const_cjstring.bLpAeXs62XK"() #19 gc "cangjie" personality ptr @"__cj_personality_v0$" {
allocas:
  %string.literal = alloca %"record.std.core:String", align 8
  call void @llvm.cj.memset.p0(ptr align 8 %string.literal, i8 0, i64 16, i1 false)
  store %"record.std.core:String" zeroinitializer, ptr %string.literal, align 8
  br label %entry

entry:                                            ; preds = %allocas
  %0 = call ptr addrspace(1) @llvm.cj.gcread.static.ref(ptr @.cjstring.backing)
  %1 = getelementptr inbounds nuw %"record.std.core:String", ptr %string.literal, i32 0, i32 0
  store ptr addrspace(1) %0, ptr %1, align 8
  %2 = load i32, ptr getelementptr inbounds nuw (%"record.std.core:String", ptr @"$const_cjstring.bLpAeXs62XK", i32 0, i32 1), align 1
  %3 = getelementptr inbounds nuw %"record.std.core:String", ptr %string.literal, i32 0, i32 1
  store i32 %2, ptr %3, align 8
  %4 = getelementptr inbounds nuw %"record.std.core:String", ptr %string.literal, i32 0, i32 2
  store i32 40, ptr %4, align 4
  %exception = call ptr addrspace(1) @"rt$CreateOverflowException_msg"(ptr %string.literal)
  call void @llvm.cj.throw.exception(ptr addrspace(1) %exception) #37
  unreachable
}

; Function Attrs: nounwind willreturn memory(argmem: read)
declare ptr addrspace(1) @llvm.cj.gcread.static.ref(ptr captures(none)) #20

; Function Attrs: noinline
declare !cj.param.layouts !86 align 8 ptr addrspace(1) @"rt$CreateOverflowException_msg"(ptr readonly captures(none)) #21 gc "cangjie"

declare void @llvm.cj.throw.exception(ptr addrspace(1))

; Function Attrs: nounwind willreturn memory(argmem: write)
declare void @llvm.cj.memset.p0(ptr writeonly captures(none), i8, i64, i1) #22

; Function Attrs: cold minsize noinline noreturn optsize
define internal void @"rt$CreateOverflowException_msg.cold.$const_cjstring.96VUqooSVCe"() #19 gc "cangjie" personality ptr @"__cj_personality_v0$" {
allocas:
  %string.literal = alloca %"record.std.core:String", align 8
  call void @llvm.cj.memset.p0(ptr align 8 %string.literal, i8 0, i64 16, i1 false)
  store %"record.std.core:String" zeroinitializer, ptr %string.literal, align 8
  br label %entry

entry:                                            ; preds = %allocas
  %0 = call ptr addrspace(1) @llvm.cj.gcread.static.ref(ptr @.cjstring.backing)
  %1 = getelementptr inbounds nuw %"record.std.core:String", ptr %string.literal, i32 0, i32 0
  store ptr addrspace(1) %0, ptr %1, align 8
  %2 = load i32, ptr getelementptr inbounds nuw (%"record.std.core:String", ptr @"$const_cjstring.96VUqooSVCe", i32 0, i32 1), align 1
  %3 = getelementptr inbounds nuw %"record.std.core:String", ptr %string.literal, i32 0, i32 1
  store i32 %2, ptr %3, align 8
  %4 = getelementptr inbounds nuw %"record.std.core:String", ptr %string.literal, i32 0, i32 2
  store i32 43, ptr %4, align 4
  %exception = call ptr addrspace(1) @"rt$CreateOverflowException_msg"(ptr %string.literal)
  call void @llvm.cj.throw.exception(ptr addrspace(1) %exception) #37
  unreachable
}

define void @"_CN7default7Aligned6<init>Hv"(ptr addrspace(1) noalias %this, ptr addrspace(1) %"$BP", ptr %outerTI) #16 gc "cangjie" personality ptr @"__cj_personality_v0$" !dbg !87 {
allocas:
  %this.debug = alloca ptr, align 8
  br label %bb0

bb0:                                              ; preds = %allocas
  %addrspacecast = addrspacecast ptr addrspace(1) %this to ptr, !dbg !92
  store ptr %addrspacecast, ptr %this.debug, align 8
    #dbg_declare(ptr %this.debug, !90, !DIExpression(DW_OP_deref), !93)
  %store.elem.addr = getelementptr inbounds nuw %"record.default:Aligned", ptr addrspace(1) %this, i32 0, i32 0, !dbg !94
  store i8 7, ptr addrspace(1) %store.elem.addr, align 1, !dbg !94
  br label %bb1, !dbg !92

bb1:                                              ; preds = %bb0
  ret void, !dbg !95
}

; Function Attrs: noinline
define noundef i64 @user.main() #23 gc "cangjie" personality ptr @"__cj_personality_v0$" !dbg !96 {
allocas:
  %alloca = alloca i64, align 8
  %alloca1 = alloca i64, align 8
  br label %bb0

bb0:                                              ; preds = %allocas
  br label %bb1, !dbg !97

bb1:                                              ; preds = %bb0
  call anyregcc void @llvm.cj.set.location(), !dbg !97
  %call = call i64 @"_CN7default6<main>Hv"(), !dbg !97
  store i64 %call, ptr %alloca1, align 8
  %0 = load i64, ptr %alloca1, align 8, !dbg !97
  store i64 %0, ptr %alloca, align 8
  %1 = load i64, ptr %alloca, align 8, !dbg !97
  ret i64 %1, !dbg !97
}

define void @main(i32 %0, ptr %1) #24 {
entry:
  call void @CJ_MRT_CjRuntimeInit()
  call void @CJ_MRT_SetCommandLineArgs(i32 %0, ptr %1)
  call void @CJ_MRT_CjRuntimeStart(ptr @"cj_entry$")
  ret void
}

define i32 @"cj_entry$"() #25 gc "cangjie" personality ptr @"__cj_personality_v0$" {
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
  %ti = load ptr, ptr addrspace(1) %post.throw, align 8, !invariant.load !5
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

declare void @_CNat27CJ_CORE_ExecAtexitCallbacksHv(ptr noalias writable sret(%Unit.Type)) #26 gc "cangjie"

; Function Attrs: nounwind
declare ptr @llvm.cj.get.exception.wrapper() #12

; Function Attrs: nounwind
declare ptr addrspace(1) @llvm.cj.post.throw.exception(ptr) #12

; Function Attrs: nounwind speculatable willreturn memory(none)
declare i1 @llvm.cj.is.subtype(ptr captures(none), ptr captures(none)) #27

declare !cj.param.layouts !98 void @_CNat8eprintlnHRNat6StringE(ptr noalias writable sret(%Unit.Type), ptr readonly captures(none)) #26 gc "cangjie"

; Function Attrs: nounwind willreturn memory(none)
declare ptr @llvm.cj.get.vtable.func(ptr, i64, i64, ptr) #28

declare void @_CNat15handleExceptionHCNat9ExceptionE(ptr noalias writable sret(%Unit.Type), ptr addrspace(1) nonnull align 8 dereferenceable(64)) #26 gc "cangjie"

declare void @CJ_MRT_CjRuntimeInit()

declare void @CJ_MRT_SetCommandLineArgs(i32, ptr)

declare void @CJ_MRT_CjRuntimeStart(ptr)

; Function Attrs: noinline
define ptr @_CGP7defaultir2Hv(ptr %param) #14 gc "cangjie" personality ptr @"__cj_personality_v0$" {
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
  %15 = call ptr asm sideeffect "", "=r,0"(ptr addrspace(1) %14) #38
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
  call void @llvm.cj.throw.exception(ptr addrspace(1) %26) #37
  unreachable

reset.export.status.2:                            ; preds = %reset.error.not.reported
  %27 = getelementptr inbounds nuw %struct.macro.reset.v2, ptr %param, i32 0, i32 0
  %28 = load ptr, ptr %27, align 1
  %29 = getelementptr inbounds nuw %struct.macro.reset.v2, ptr %param, i32 0, i32 1
  %30 = load ptr, ptr %29, align 1
  %31 = call i32 @wrapper.reset.notify.v2(ptr %28, ptr %30, i32 4, ptr null, i64 0, ptr @.macro.reset.v2.failure.1, i64 60)
  %32 = load ptr addrspace(1), ptr %macro.reset.original.exception, align 8
  call void @llvm.cj.throw.exception(ptr addrspace(1) %32) #37
  unreachable

reset.export.status.3:                            ; preds = %reset.error.not.reported
  %33 = getelementptr inbounds nuw %struct.macro.reset.v2, ptr %param, i32 0, i32 0
  %34 = load ptr, ptr %33, align 1
  %35 = getelementptr inbounds nuw %struct.macro.reset.v2, ptr %param, i32 0, i32 1
  %36 = load ptr, ptr %35, align 1
  %37 = call i32 @wrapper.reset.notify.v2(ptr %34, ptr %36, i32 4, ptr null, i64 0, ptr @.macro.reset.v2.failure.2, i64 60)
  %38 = load ptr addrspace(1), ptr %macro.reset.original.exception, align 8
  call void @llvm.cj.throw.exception(ptr addrspace(1) %38) #37
  unreachable

reset.export.status.4:                            ; preds = %reset.error.not.reported
  %39 = getelementptr inbounds nuw %struct.macro.reset.v2, ptr %param, i32 0, i32 0
  %40 = load ptr, ptr %39, align 1
  %41 = getelementptr inbounds nuw %struct.macro.reset.v2, ptr %param, i32 0, i32 1
  %42 = load ptr, ptr %41, align 1
  %43 = call i32 @wrapper.reset.notify.v2(ptr %40, ptr %42, i32 3, ptr null, i64 0, ptr @.macro.reset.v2.failure.3, i64 60)
  %44 = load ptr addrspace(1), ptr %macro.reset.original.exception, align 8
  call void @llvm.cj.throw.exception(ptr addrspace(1) %44) #37
  unreachable

reset.export.status.5:                            ; preds = %reset.error.not.reported
  %45 = getelementptr inbounds nuw %struct.macro.reset.v2, ptr %param, i32 0, i32 0
  %46 = load ptr, ptr %45, align 1
  %47 = getelementptr inbounds nuw %struct.macro.reset.v2, ptr %param, i32 0, i32 1
  %48 = load ptr, ptr %47, align 1
  %49 = call i32 @wrapper.reset.notify.v2(ptr %46, ptr %48, i32 4, ptr null, i64 0, ptr @.macro.reset.v2.failure.4, i64 60)
  %50 = load ptr addrspace(1), ptr %macro.reset.original.exception, align 8
  call void @llvm.cj.throw.exception(ptr addrspace(1) %50) #37
  unreachable

reset.export.unknown.status:                      ; preds = %reset.error.not.reported
  %51 = getelementptr inbounds nuw %struct.macro.reset.v2, ptr %param, i32 0, i32 0
  %52 = load ptr, ptr %51, align 1
  %53 = getelementptr inbounds nuw %struct.macro.reset.v2, ptr %param, i32 0, i32 1
  %54 = load ptr, ptr %53, align 1
  %55 = call i32 @wrapper.reset.notify.v2(ptr %52, ptr %54, i32 4, ptr null, i64 0, ptr @.macro.reset.v2.failure.5, i64 98)
  %56 = load ptr addrspace(1), ptr %macro.reset.original.exception, align 8
  call void @llvm.cj.throw.exception(ptr addrspace(1) %56) #37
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
  call void @llvm.cj.throw.exception(ptr addrspace(1) %62) #37
  unreachable
}

; Function Attrs: noinline
define void @_CGP7defaultifHv() #14 gc "cangjie" personality ptr @"__cj_personality_v0$" {
entry:
  call void @_CGPatifHv()
  store i1 false, ptr @has_invoked_pkg_init_literal, align 8
  store i1 false, ptr @"$has_applied_pkg_init_func", align 8
  ret void
}

; Function Attrs: noinline
declare void @_CGPatifHv() #29

; Function Attrs: noinline
define private i32 @wrapper.reset.notify.v2(ptr %0, ptr %1, i32 %2, ptr %3, i64 %4, ptr %5, i64 %6) #30 {
entry:
  %7 = call i32 %0(ptr %1, i32 %2, ptr %3, i64 %4, ptr %5, i64 %6)
  ret i32 %7
}

declare noundef i32 @_CNat20reportResetFailureV1HCNat3AnyEPhPuPu(ptr addrspace(1), ptr, ptr, ptr) #26 gc "cangjie"

declare ptr @_CN6rt_obj18rtObjGetTypeForAnyHPu(ptr) #31 gc "cangjie"

declare ptr @_CN6rt_obj16rtObjGetTypeNameHPu(ptr) #31 gc "cangjie"

declare i32 @CJ_MCC_PackageInitBegin(ptr, ptr, i32, ptr) #32

; Function Attrs: nounwind
declare void @CJ_MCC_PackageInitComplete(ptr) #33

; Function Attrs: nounwind
declare void @CJ_MCC_PackageInitFail(ptr, i32) #33

; Function Attrs: noreturn nounwind
declare void @CJ_MCC_PackageInitAbort(ptr, ptr, i32, i32) #34

declare ptr addrspace(1) @llvm.cj.malloc.array(ptr, i64, i64)

; Function Attrs: nocallback nofree nosync nounwind willreturn memory(argmem: readwrite)
declare void @llvm.memcpy.p1.p0.i64(ptr addrspace(1) noalias writeonly captures(none), ptr noalias readonly captures(none), i64, i1 immarg) #35

; Function Attrs: nounwind willreturn memory(argmem: readwrite)
declare void @llvm.cj.gcwrite.static.ref(ptr addrspace(1), ptr captures(none)) #36

attributes #0 = { "CFileKlass" "NotModifiableClass" }
attributes #1 = { "CJGlobalValue" }
attributes #2 = { "cjstring_literal" }
attributes #3 = { "CFileKlass" }
attributes #4 = { "CJTypeName" }
attributes #5 = { "CJTIFields" }
attributes #6 = { "CJTIOffsets" }
attributes #7 = { "CFileStaticGenericTI" }
attributes #8 = { minsize noinline optsize "cjinit" "frame-pointer"="all" "no-realign-stack" }
attributes #9 = { minsize optsize "frame-pointer"="all" "no-realign-stack" }
attributes #10 = { nounwind memory(inaccessiblemem: readwrite) }
attributes #11 = { minsize noinline optsize "frame-pointer"="all" "no-realign-stack" }
attributes #12 = { nounwind }
attributes #13 = { minsize noinline optsize "cj.string.materialize" "frame-pointer"="all" "no-realign-stack" }
attributes #14 = { noinline "frame-pointer"="all" "no-realign-stack" }
attributes #15 = { nocallback nofree nosync nounwind willreturn memory(argmem: write) }
attributes #16 = { "frame-pointer"="all" "no-realign-stack" "record_mut" "thisParamHasBP" }
attributes #17 = { nounwind memory(argmem: readwrite) }
attributes #18 = { "cfunc" "cj2c" }
attributes #19 = { cold minsize noinline noreturn optsize "frame-pointer"="all" "no-realign-stack" }
attributes #20 = { nounwind willreturn memory(argmem: read) }
attributes #21 = { noinline "cj.exception.factory" "frame-pointer"="all" "no-realign-stack" }
attributes #22 = { nounwind willreturn memory(argmem: write) }
attributes #23 = { noinline "cjinit" "frame-pointer"="all" "no-realign-stack" }
attributes #24 = { "cjinit" }
attributes #25 = { "cjinit" "frame-pointer"="all" "no-realign-stack" }
attributes #26 = { "frame-pointer"="all" "no-realign-stack" }
attributes #27 = { nounwind speculatable willreturn memory(none) }
attributes #28 = { nounwind willreturn memory(none) }
attributes #29 = { noinline }
attributes #30 = { noinline "cj2c" }
attributes #31 = { "frame-pointer"="all" "gc-leaf-function" "no-realign-stack" }
attributes #32 = { "cj-runtime" }
attributes #33 = { nounwind "cj-runtime" }
attributes #34 = { noreturn nounwind "cj-runtime" }
attributes #35 = { nocallback nofree nosync nounwind willreturn memory(argmem: readwrite) }
attributes #36 = { nounwind willreturn memory(argmem: readwrite) }
attributes #37 = { cold }
attributes #38 = { "gc-leaf-function" }

!llvm.module.flags = !{!23, !24, !25, !26, !27, !28}
!llvm.dbg.cu = !{!29}
!pkg_init_func = !{!31}
!pkg_info = !{!32}
!types = !{!1, !10}
!functions = !{}
!global_variables = !{}

!0 = !{%"record.default:Aligned" undef}
!1 = !{!"default:Aligned.ti", !"", !2, !5, !6, !5, !4}
!2 = !{!3}
!3 = !{i32 0, !"x", !4}
!4 = !{!"reflectVersion1", !"none"}
!5 = !{}
!6 = !{!7}
!7 = !{!"init", !"Unit.ti", !"_CN7default7Aligned6<init>Hv", !5, !5, !8}
!8 = !{!"public", !"reflectVersion1", !"none"}
!9 = !{%"record.default:Wrapped" undef}
!10 = !{!"default:Wrapped.ti", !"", !11, !5, !14, !5, !4}
!11 = !{!12, !13}
!12 = !{i32 0, !"a", !4}
!13 = !{i32 1, !"b", !4}
!14 = !{!15}
!15 = !{!"init", !"Unit.ti", !"_CN7default7Wrapped6<init>Hv", !5, !5, !8}
!16 = !{!"b"}
!17 = !{%"ObjLayout.std.core:OutOfMemoryError" undef}
!18 = !{%"ObjLayout.std.core:Error" undef}
!19 = !{%"ObjLayout.std.core:Exception" undef}
!20 = !{%ArrayLayout.UInt8 undef}
!21 = !{%UInt8.Type undef}
!22 = !{%Unit.Type undef}
!23 = !{i32 2, !"CJBC", i32 1}
!24 = !{i32 2, !"Cangjie_OPT", i32 0}
!25 = !{i32 2, !"CJ.CangjieRuntimeABI", i32 1}
!26 = !{i32 2, !"CJ.NativeRuntimeABI", i32 1}
!27 = !{i32 2, !"Debug Info Version", i32 3}
!28 = !{i32 2, !"Dwarf Version", i32 4}
!29 = distinct !DICompileUnit(language: DW_LANG_C_plus_plus_14, file: !30, producer: "Cangjie Compiler", isOptimized: false, runtimeVersion: 0, emissionKind: FullDebug, splitDebugInlining: false)
!30 = !DIFile(filename: "0-default", directory: ".")
!31 = !{!"_CGP7defaultiiHv"}
!32 = !{i32 1, !"", !"default", !"default", !"default_default", !""}
!33 = distinct !DISubprogram(name: "_CGP7defaultfiHv", linkageName: "_CGP7defaultfiHv", scope: !35, file: !34, type: !36, flags: DIFlagArtificial | DIFlagPrototyped, spFlags: DISPFlagDefinition, unit: !29)
!34 = !DIFile(filename: "", directory: "")
!35 = !DINamespace(name: "default", scope: null)
!36 = !DISubroutineType(types: !37)
!37 = !{!38}
!38 = !DICompositeType(tag: DW_TAG_structure_type, name: "Unit", file: !30, size: 8, align: 1, elements: !5, identifier: "Unit.Type")
!39 = !DILocation(line: 0, scope: !33, isImplicitCode: true)
!40 = distinct !DISubprogram(name: "_CGP7defaultflHv", linkageName: "_CGP7defaultflHv", scope: !35, file: !34, type: !36, flags: DIFlagArtificial | DIFlagPrototyped, spFlags: DISPFlagDefinition, unit: !29)
!41 = !DILocation(line: 0, scope: !40, isImplicitCode: true)
!42 = distinct !DISubprogram(name: "_CGP7defaultiiHv", linkageName: "_CGP7defaultiiHv", scope: !35, file: !34, type: !36, flags: DIFlagArtificial | DIFlagPrototyped, spFlags: DISPFlagDefinition, unit: !29)
!43 = !DILocation(line: 0, scope: !42)
!44 = !DILocation(line: 0, scope: !42, isImplicitCode: true)
!45 = distinct !DISubprogram(name: "_CGP7defaultilHv", linkageName: "_CGP7defaultilHv", scope: !35, file: !34, type: !36, flags: DIFlagArtificial | DIFlagPrototyped, spFlags: DISPFlagDefinition, unit: !29)
!46 = !DILocation(line: 0, scope: !45)
!47 = !DILocation(line: 0, scope: !45, isImplicitCode: true)
!48 = distinct !DISubprogram(name: "main", linkageName: "_CN7default6<main>Hv", scope: !35, file: !49, line: 6, type: !50, scopeLine: 6, flags: DIFlagPrototyped, spFlags: DISPFlagDefinition, unit: !29, retainedNodes: !54)
!49 = !DIFile(filename: "nested.cj", directory: "/tmp/wave24_codex_formal/codegen_abi_rtti_dwarf/nested")
!50 = !DISubroutineType(types: !51)
!51 = !{!52}
!52 = !DIDerivedType(tag: DW_TAG_typedef, name: "Int64", file: !30, baseType: !53)
!53 = !DIBasicType(name: "Int64", size: 64, encoding: DW_ATE_signed)
!54 = !{!55}
!55 = !DILocalVariable(name: "w", scope: !48, file: !49, line: 7, type: !56)
!56 = !DIDerivedType(tag: DW_TAG_const_type, baseType: !57)
!57 = distinct !DICompositeType(tag: DW_TAG_structure_type, name: "Wrapped", scope: !35, file: !49, line: 4, size: 256, align: 16, elements: !58, identifier: "$0_Struct-_CN7default7WrappedE")
!58 = !{!59, !62}
!59 = !DIDerivedType(tag: DW_TAG_member, name: "a", scope: !57, file: !49, line: 1, baseType: !60, size: 8, align: 16)
!60 = !DIDerivedType(tag: DW_TAG_typedef, name: "UInt8", file: !30, baseType: !61)
!61 = !DIBasicType(name: "UInt8", size: 8, encoding: DW_ATE_unsigned)
!62 = !DIDerivedType(tag: DW_TAG_member, name: "b", scope: !57, file: !49, line: 1, baseType: !63, size: 128, align: 16, offset: 128)
!63 = distinct !DICompositeType(tag: DW_TAG_structure_type, name: "Aligned", scope: !35, file: !49, line: 2, size: 128, align: 16, elements: !64, identifier: "$0_Struct-_CN7default7AlignedE")
!64 = !{!65}
!65 = !DIDerivedType(tag: DW_TAG_member, name: "x", scope: !63, file: !49, line: 1, baseType: !60, size: 8, align: 16)
!66 = !DILocation(line: 0, scope: !48, isImplicitCode: true)
!67 = !DILocation(line: 7, column: 5, scope: !48)
!68 = !DILocation(line: 7, column: 34, scope: !48)
!69 = !{{ [15 x i8] } undef}
!70 = !DILocation(line: 7, column: 22, scope: !48)
!71 = !DILocation(line: 8, column: 18, scope: !48)
!72 = !DILocation(line: 8, column: 12, scope: !48)
!73 = !{!"branch_weights", i32 2000, i32 1}
!74 = !DILocation(line: 8, column: 5, scope: !48)
!75 = distinct !DISubprogram(name: "init", linkageName: "_CN7default7Wrapped6<init>Hv", scope: !57, file: !49, line: 4, type: !76, scopeLine: 4, flags: DIFlagPrototyped, spFlags: DISPFlagDefinition, unit: !29, declaration: !77, retainedNodes: !78)
!76 = !DISubroutineType(types: !5)
!77 = !DISubprogram(name: "init", linkageName: "_CN7default7Wrapped6<init>Hv", scope: !57, file: !49, line: 4, type: !76, scopeLine: 4, flags: DIFlagPrototyped, spFlags: 0)
!78 = !{!79}
!79 = !DILocalVariable(name: "this", arg: 1, scope: !75, file: !34, type: !56, flags: DIFlagArtificial | DIFlagObjectPointer)
!80 = !DILocation(line: 0, scope: !75, isImplicitCode: true)
!81 = !DILocation(line: 0, scope: !75)
!82 = !DILocation(line: 4, column: 18, scope: !75)
!83 = !DILocation(line: 4, column: 53, scope: !75)
!84 = !DILocation(line: 4, column: 36, scope: !75)
!85 = !DILocation(line: 4, column: 15, scope: !75)
!86 = !{i32 0, %"record.std.core:String" undef}
!87 = distinct !DISubprogram(name: "init", linkageName: "_CN7default7Aligned6<init>Hv", scope: !63, file: !49, line: 2, type: !76, scopeLine: 2, flags: DIFlagPrototyped, spFlags: DISPFlagDefinition, unit: !29, declaration: !88, retainedNodes: !89)
!88 = !DISubprogram(name: "init", linkageName: "_CN7default7Aligned6<init>Hv", scope: !63, file: !49, line: 2, type: !76, scopeLine: 2, flags: DIFlagPrototyped, spFlags: 0)
!89 = !{!90}
!90 = !DILocalVariable(name: "this", arg: 1, scope: !87, file: !34, type: !91, flags: DIFlagArtificial | DIFlagObjectPointer)
!91 = !DIDerivedType(tag: DW_TAG_const_type, baseType: !63)
!92 = !DILocation(line: 0, scope: !87, isImplicitCode: true)
!93 = !DILocation(line: 0, scope: !87)
!94 = !DILocation(line: 2, column: 18, scope: !87)
!95 = !DILocation(line: 2, column: 15, scope: !87)
!96 = distinct !DISubprogram(name: "$mainInvoke", linkageName: "user.main", scope: !35, file: !34, type: !50, flags: DIFlagPrototyped, spFlags: DISPFlagDefinition, unit: !29)
!97 = !DILocation(line: 0, scope: !96, isImplicitCode: true)
!98 = !{i32 1, %"record.std.core:String" undef}
