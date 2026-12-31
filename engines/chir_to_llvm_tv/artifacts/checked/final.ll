; ModuleID = '0-checked'
source_filename = "0-checked"
target datalayout = "e-m:e-i64:64-i128:128-f80:128-n8:16:32:64-S128"
target triple = "x86_64-unknown-linux-gnu"

%"record.std.core:String" = type { ptr addrspace(1), i32, i32 }
%TypeInfo = type { ptr, i8, i8, i16, i32, ptr, i32, i8, i8, i16, ptr, ptr, ptr, ptr, ptr, ptr, ptr, ptr }
%ArrayLayout.UInt8 = type { %ArrayBase, [0 x i8] }
%ArrayBase = type { i64 }
%UInt8.Type = type { i8 }
%TypeTemplate = type { ptr, i8, i8, i16, i16, ptr, ptr, ptr, ptr, ptr, i16 }
%Int8.Type = type { i8 }
%UInt16.Type = type { i16 }
%Int32.Type = type { i32 }
%Int16.Type = type { i16 }
%Int64.Type = type { i64 }
%UInt32.Type = type { i32 }
%struct.macro.reset.v2 = type { ptr, ptr }

@"$has_applied_pkg_init_func" = internal global i1 false, align 8, !GlobalVarType !0 #0
@has_invoked_pkg_init_literal = internal global i1 false, align 8, !GlobalVarType !0 #0
@"$const_cjstring.9Uf5gGDYHOV" = private constant %"record.std.core:String" { ptr addrspace(1) null, i32 3, i32 3 } #1
@.cjstring.backing = private global ptr addrspace(1) null #0
@"$const_cjstring.7wrqXNUnPzv" = private constant %"record.std.core:String" { ptr addrspace(1) null, i32 0, i32 3 } #1
@"$const_cjstring.ciQh56PO1Hn" = private constant %"record.std.core:String" { ptr addrspace(1) null, i32 6, i32 3 } #1
@"$const_cjstring.fu-iD9NqonN" = private constant %"record.std.core:String" { ptr addrspace(1) null, i32 9, i32 40 } #1
@"$const_cjstring.aYP1u+BpQmo" = private constant %"record.std.core:String" { ptr addrspace(1) null, i32 49, i32 43 } #1
@cj.sdk.version = private global [27 x i8] c"1.2.0-alpha.20260721165458\00", align 1
@.macro.reset.v2.failure = private unnamed_addr constant [61 x i8] c"reportResetFailureV1 status=-1; original details unavailable\00", align 1
@.macro.reset.v2.failure.1 = private unnamed_addr constant [61 x i8] c"reportResetFailureV1 status=-2; original details unavailable\00", align 1
@.macro.reset.v2.failure.2 = private unnamed_addr constant [61 x i8] c"reportResetFailureV1 status=-3; original details unavailable\00", align 1
@.macro.reset.v2.failure.3 = private unnamed_addr constant [61 x i8] c"reportResetFailureV1 status=-4; original details unavailable\00", align 1
@.macro.reset.v2.failure.4 = private unnamed_addr constant [61 x i8] c"reportResetFailureV1 status=-5; original details unavailable\00", align 1
@.macro.reset.v2.failure.5 = private unnamed_addr constant [99 x i8] c"reportResetFailureV1 returned a status outside its declared contract; original details unavailable\00", align 1
@.macro.reset.v2.failure.6 = private unnamed_addr constant [74 x i8] c"reportResetFailureV1 threw before returning; original details unavailable\00", align 1
@"$const_cjstring_data.aZUGJH6t3Nv" = private unnamed_addr constant [92 x i8] c"submuladdThe result would be less than Int16.Min.The result would be greater than Int16.Max."
@"RawArray<UInt8>.ti" = linkonce_odr hidden global %TypeInfo { ptr @"RawArray<UInt8>.name", i8 -126, i8 0, i16 0, i32 1, ptr null, i32 0, i8 1, i8 0, i16 -32768, ptr null, ptr @RawArray.tt, ptr null, ptr null, ptr @UInt8.ti, ptr null, ptr null, ptr null }, !RelatedType !1 #2
@"RawArray<UInt8>.name" = private unnamed_addr constant [16 x i8] c"RawArray<UInt8>\00", align 1 #3
@UInt8.ti = external global %TypeInfo, !RelatedType !2 #2
@RawArray.tt = external global %TypeTemplate
@Int8.ti = external global %TypeInfo, !RelatedType !3 #2
@UInt16.ti = external global %TypeInfo, !RelatedType !4 #2
@Int32.ti = external global %TypeInfo, !RelatedType !5 #2
@Int16.ti = external global %TypeInfo, !RelatedType !6 #2
@Int64.ti = external global %TypeInfo, !RelatedType !7 #2
@UInt32.ti = external global %TypeInfo, !RelatedType !8 #2

; Function Attrs: minsize noinline optsize
define internal void @_CGP7checkedfiHv() #4 gc "cangjie" personality ptr @"__cj_personality_v0$" !dbg !50 {
bb0:
  call void @_CGPatiiHv(), !dbg !54
  ret void, !dbg !54
}

define private i32 @"__cj_personality_v0$"(...) {
entry:
  ret i32 0
}

; Function Attrs: minsize optsize
declare void @_CGPatiiHv() #5 gc "cangjie"

; Function Attrs: minsize noinline optsize
define internal void @_CGP7checkedflHv() #4 gc "cangjie" personality ptr @"__cj_personality_v0$" !dbg !55 {
bb0:
  call void @_CGPatilHv(), !dbg !56
  ret void, !dbg !56
}

; Function Attrs: minsize optsize
declare void @_CGPatilHv() #5 gc "cangjie"

; Function Attrs: minsize noinline optsize
define void @_CGP7checkediiHv() #4 gc "cangjie" personality ptr @"__cj_personality_v0$" !dbg !57 {
bb0:
  call void @checked.cjstring.materialize.0(), !dbg !58
  %0 = load i1, ptr @"$has_applied_pkg_init_func", align 8, !dbg !59
  br i1 %0, label %bb1, label %bb2, !dbg !59

bb1:                                              ; preds = %bb0
  ret void, !dbg !59

bb2:                                              ; preds = %bb0
  call void @_CGP7checkedilHv(), !dbg !58
  store i1 true, ptr @"$has_applied_pkg_init_func", align 8
  call void @_CGP7checkedfiHv(), !dbg !59
  call void @llvm.cj.pre.initialize.package(ptr null), !dbg !59
  ret void, !dbg !59
}

; Function Attrs: nounwind
declare void @llvm.cj.pre.initialize.package(ptr) #6

; Function Attrs: minsize noinline optsize
define hidden void @checked.cjstring.materialize.0() #7 gc "cangjie" personality ptr @"__cj_personality_v0$" {
allocas:
  %cache.owner.token = alloca ptr, align 8
  br label %entry

entry:                                            ; preds = %allocas
  store ptr null, ptr %cache.owner.token, align 8
  %cache.begin = call i32 @CJ_MCC_PackageInitBegin(ptr @_CGP7checkediiHv, ptr @checked.cjstring.materialize.0, i32 0, ptr %cache.owner.token)
  %0 = icmp eq i32 %cache.begin, 0
  br i1 %0, label %cache.execute, label %cache.check.ready

cache.execute:                                    ; preds = %entry
  %1 = load ptr, ptr %cache.owner.token, align 8
  %rawarray = invoke noalias ptr addrspace(1) @llvm.cj.malloc.array(ptr @"RawArray<UInt8>.ti", i64 92, i64 1)
          to label %normalDest unwind label %cache.unwind

normalDest:                                       ; preds = %cache.execute
  %2 = getelementptr inbounds ptr, ptr addrspace(1) %rawarray, i32 1
  %arr.idx.get.gep = getelementptr inbounds %ArrayLayout.UInt8, ptr addrspace(1) %2, i32 0, i32 1, i64 0
  call void @llvm.memcpy.p1.p0.i64(ptr addrspace(1) align 1 %arr.idx.get.gep, ptr align 1 @"$const_cjstring_data.aZUGJH6t3Nv", i64 92, i1 false)
  call void @llvm.cj.gcwrite.static.ref(ptr addrspace(1) %rawarray, ptr @.cjstring.backing)
  call void @CJ_MCC_PackageInitComplete(ptr %1)
  br label %cache.done

cache.check.ready:                                ; preds = %entry
  %3 = icmp eq i32 %cache.begin, 1
  br i1 %3, label %cache.done, label %cache.abort

cache.done:                                       ; preds = %normalDest, %cache.check.ready
  ret void

cache.unwind:                                     ; preds = %cache.execute
  %landingpad = landingpad token
          cleanup
  call void @CJ_MCC_PackageInitFail(ptr %1, i32 1)
  resume token %landingpad

cache.abort:                                      ; preds = %cache.check.ready
  call void @CJ_MCC_PackageInitAbort(ptr @_CGP7checkediiHv, ptr @checked.cjstring.materialize.0, i32 0, i32 %cache.begin)
  unreachable
}

; Function Attrs: minsize noinline optsize
define void @_CGP7checkedilHv() #4 gc "cangjie" personality ptr @"__cj_personality_v0$" !dbg !60 {
bb0:
  call void @checked.cjstring.materialize.0(), !dbg !61
  %0 = load i1, ptr @has_invoked_pkg_init_literal, align 8, !dbg !62
  br i1 %0, label %bb1, label %bb2, !dbg !62

bb1:                                              ; preds = %bb0
  ret void, !dbg !62

bb2:                                              ; preds = %bb0
  store i1 true, ptr @has_invoked_pkg_init_literal, align 8
  call void @_CGP7checkedflHv(), !dbg !62
  ret void, !dbg !62
}

; Function Attrs: inlinehint
define noundef i8 @_CN7checked3mulHaa(i8 noundef %x, i8 noundef %y) #8 gc "cangjie" personality ptr @"__cj_personality_v0$" !dbg !63 !ReflectionFunc !20 {
allocas:
  %alloca = alloca i8, align 1
  br label %bb0

bb0:                                              ; preds = %allocas
  %mul.overflow = call { i8, i1 } @llvm.smul.with.overflow.i8(i8 %x, i8 %y), !dbg !65
  %0 = extractvalue { i8, i1 } %mul.overflow, 1, !dbg !65
  %1 = call i1 @llvm.expect.i1(i1 %0, i1 false), !dbg !65
  br i1 %1, label %overflow, label %normal, !dbg !65, !prof !66

normal:                                           ; preds = %bb0
  %2 = extractvalue { i8, i1 } %mul.overflow, 0, !dbg !65
  store i8 %2, ptr %alloca, align 1
  %3 = load i8, ptr %alloca, align 1, !dbg !65
  ret i8 %3, !dbg !65

overflow:                                         ; preds = %bb0
  call void @"rt$CreateOverflowException_msg.cold.$const_cjstring.9Uf5gGDYHOV"(), !dbg !65
  unreachable, !dbg !65
}

; Function Attrs: nocallback nocreateundeforpoison nofree nosync nounwind speculatable willreturn memory(none)
declare { i8, i1 } @llvm.smul.with.overflow.i8(i8, i8) #9

; Function Attrs: nocallback nofree nosync nounwind willreturn memory(none)
declare i1 @llvm.expect.i1(i1, i1) #10

; Function Attrs: cold minsize noinline noreturn optsize
define internal void @"rt$CreateOverflowException_msg.cold.$const_cjstring.9Uf5gGDYHOV"() #11 gc "cangjie" personality ptr @"__cj_personality_v0$" {
allocas:
  %string.literal = alloca %"record.std.core:String", align 8
  call void @llvm.cj.memset.p0(ptr align 8 %string.literal, i8 0, i64 16, i1 false)
  br label %entry

entry:                                            ; preds = %allocas
  %0 = call ptr addrspace(1) @llvm.cj.gcread.static.ref(ptr @.cjstring.backing)
  %1 = getelementptr inbounds nuw %"record.std.core:String", ptr %string.literal, i32 0, i32 0
  store ptr addrspace(1) %0, ptr %1, align 8
  %2 = load i32, ptr getelementptr inbounds nuw (%"record.std.core:String", ptr @"$const_cjstring.9Uf5gGDYHOV", i32 0, i32 1), align 1
  %3 = getelementptr inbounds nuw %"record.std.core:String", ptr %string.literal, i32 0, i32 1
  store i32 %2, ptr %3, align 8
  %4 = getelementptr inbounds nuw %"record.std.core:String", ptr %string.literal, i32 0, i32 2
  store i32 3, ptr %4, align 4
  %exception = call ptr addrspace(1) @"rt$CreateOverflowException_msg"(ptr %string.literal)
  call void @llvm.cj.throw.exception(ptr addrspace(1) %exception) #25
  unreachable
}

; Function Attrs: nounwind willreturn memory(argmem: read)
declare ptr addrspace(1) @llvm.cj.gcread.static.ref(ptr captures(none)) #12

; Function Attrs: noinline
declare !cj.param.layouts !67 align 8 ptr addrspace(1) @"rt$CreateOverflowException_msg"(ptr readonly captures(none)) #13 gc "cangjie"

declare void @llvm.cj.throw.exception(ptr addrspace(1))

; Function Attrs: nounwind willreturn memory(argmem: write)
declare void @llvm.cj.memset.p0(ptr writeonly captures(none), i8, i64, i1) #14

; Function Attrs: inlinehint
define noundef i16 @_CN7checked3subHtt(i16 noundef %x, i16 noundef %y) #8 gc "cangjie" personality ptr @"__cj_personality_v0$" !dbg !68 !ReflectionFunc !27 {
allocas:
  %alloca = alloca i16, align 2
  br label %bb0

bb0:                                              ; preds = %allocas
  %sub.overflow = call { i16, i1 } @llvm.usub.with.overflow.i16(i16 %x, i16 %y), !dbg !69
  %0 = extractvalue { i16, i1 } %sub.overflow, 1, !dbg !69
  %1 = call i1 @llvm.expect.i1(i1 %0, i1 false), !dbg !69
  br i1 %1, label %overflow, label %normal, !dbg !69, !prof !66

normal:                                           ; preds = %bb0
  %2 = extractvalue { i16, i1 } %sub.overflow, 0, !dbg !69
  store i16 %2, ptr %alloca, align 2
  %3 = load i16, ptr %alloca, align 2, !dbg !69
  ret i16 %3, !dbg !69

overflow:                                         ; preds = %bb0
  call void @"rt$CreateOverflowException_msg.cold.$const_cjstring.7wrqXNUnPzv"(), !dbg !69
  unreachable, !dbg !69
}

; Function Attrs: nocallback nocreateundeforpoison nofree nosync nounwind speculatable willreturn memory(none)
declare { i16, i1 } @llvm.usub.with.overflow.i16(i16, i16) #9

; Function Attrs: cold minsize noinline noreturn optsize
define internal void @"rt$CreateOverflowException_msg.cold.$const_cjstring.7wrqXNUnPzv"() #11 gc "cangjie" personality ptr @"__cj_personality_v0$" {
allocas:
  %string.literal = alloca %"record.std.core:String", align 8
  call void @llvm.cj.memset.p0(ptr align 8 %string.literal, i8 0, i64 16, i1 false)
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
  call void @llvm.cj.throw.exception(ptr addrspace(1) %exception) #25
  unreachable
}

; Function Attrs: inlinehint
define noundef i32 @_CN7checked3sumHii(i32 noundef %x, i32 noundef %y) #8 gc "cangjie" personality ptr @"__cj_personality_v0$" !dbg !70 !ReflectionFunc !31 {
allocas:
  %alloca = alloca i32, align 4
  br label %bb0

bb0:                                              ; preds = %allocas
  %add.overflow = call { i32, i1 } @llvm.sadd.with.overflow.i32(i32 %x, i32 %y), !dbg !71
  %0 = extractvalue { i32, i1 } %add.overflow, 1, !dbg !71
  %1 = call i1 @llvm.expect.i1(i1 %0, i1 false), !dbg !71
  br i1 %1, label %overflow, label %normal, !dbg !71, !prof !66

normal:                                           ; preds = %bb0
  %2 = extractvalue { i32, i1 } %add.overflow, 0, !dbg !71
  store i32 %2, ptr %alloca, align 4
  %3 = load i32, ptr %alloca, align 4, !dbg !71
  ret i32 %3, !dbg !71

overflow:                                         ; preds = %bb0
  call void @"rt$CreateOverflowException_msg.cold.$const_cjstring.ciQh56PO1Hn"(), !dbg !71
  unreachable, !dbg !71
}

; Function Attrs: nocallback nocreateundeforpoison nofree nosync nounwind speculatable willreturn memory(none)
declare { i32, i1 } @llvm.sadd.with.overflow.i32(i32, i32) #9

; Function Attrs: cold minsize noinline noreturn optsize
define internal void @"rt$CreateOverflowException_msg.cold.$const_cjstring.ciQh56PO1Hn"() #11 gc "cangjie" personality ptr @"__cj_personality_v0$" {
allocas:
  %string.literal = alloca %"record.std.core:String", align 8
  call void @llvm.cj.memset.p0(ptr align 8 %string.literal, i8 0, i64 16, i1 false)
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
  call void @llvm.cj.throw.exception(ptr addrspace(1) %exception) #25
  unreachable
}

; Function Attrs: inlinehint
define noundef i16 @_CN7checked4diffHss(i16 noundef %x, i16 noundef %y) #8 gc "cangjie" personality ptr @"__cj_personality_v0$" !dbg !72 !ReflectionFunc !35 {
allocas:
  %alloca = alloca i16, align 2
  br label %bb0

bb0:                                              ; preds = %allocas
  %sub.overflow = call { i16, i1 } @llvm.ssub.with.overflow.i16(i16 %x, i16 %y), !dbg !73
  %0 = extractvalue { i16, i1 } %sub.overflow, 1, !dbg !73
  %1 = call i1 @llvm.expect.i1(i1 %0, i1 false), !dbg !73
  br i1 %1, label %overflow, label %normal, !dbg !73, !prof !66

normal:                                           ; preds = %bb0
  %2 = extractvalue { i16, i1 } %sub.overflow, 0, !dbg !73
  store i16 %2, ptr %alloca, align 2
  %3 = load i16, ptr %alloca, align 2, !dbg !73
  ret i16 %3, !dbg !73

overflow:                                         ; preds = %bb0
  call void @"rt$CreateOverflowException_msg.cold.$const_cjstring.7wrqXNUnPzv"(), !dbg !73
  unreachable, !dbg !73
}

; Function Attrs: nocallback nocreateundeforpoison nofree nosync nounwind speculatable willreturn memory(none)
declare { i16, i1 } @llvm.ssub.with.overflow.i16(i16, i16) #9

; Function Attrs: inlinehint
define noundef i8 @_CN7checked4mulUHhh(i8 noundef %x, i8 noundef %y) #8 gc "cangjie" personality ptr @"__cj_personality_v0$" !dbg !74 !ReflectionFunc !39 {
allocas:
  %alloca = alloca i8, align 1
  br label %bb0

bb0:                                              ; preds = %allocas
  %mul.overflow = call { i8, i1 } @llvm.umul.with.overflow.i8(i8 %x, i8 %y), !dbg !75
  %0 = extractvalue { i8, i1 } %mul.overflow, 1, !dbg !75
  %1 = call i1 @llvm.expect.i1(i1 %0, i1 false), !dbg !75
  br i1 %1, label %overflow, label %normal, !dbg !75, !prof !66

normal:                                           ; preds = %bb0
  %2 = extractvalue { i8, i1 } %mul.overflow, 0, !dbg !75
  store i8 %2, ptr %alloca, align 1
  %3 = load i8, ptr %alloca, align 1, !dbg !75
  ret i8 %3, !dbg !75

overflow:                                         ; preds = %bb0
  call void @"rt$CreateOverflowException_msg.cold.$const_cjstring.9Uf5gGDYHOV"(), !dbg !75
  unreachable, !dbg !75
}

; Function Attrs: nocallback nocreateundeforpoison nofree nosync nounwind speculatable willreturn memory(none)
declare { i8, i1 } @llvm.umul.with.overflow.i8(i8, i8) #9

; Function Attrs: inlinehint
define noundef i16 @_CN7checked4sizeHl(i64 noundef %x) #8 gc "cangjie" personality ptr @"__cj_personality_v0$" !dbg !76 !ReflectionFunc !43 {
allocas:
  %alloca = alloca i16, align 2
  br label %bb0

bb0:                                              ; preds = %allocas
  %i2i.lower = icmp sle i64 -32768, %x, !dbg !77
  br i1 %i2i.lower, label %lower.bound.ok, label %lower.bound.overflow, !dbg !77, !prof !78

lower.bound.ok:                                   ; preds = %bb0
  %i2i.upper = icmp sle i64 %x, 32767, !dbg !77
  br i1 %i2i.upper, label %upper.bound.ok, label %upper.bound.overflow, !dbg !77, !prof !78

upper.bound.ok:                                   ; preds = %lower.bound.ok
  %sextortrunc = trunc i64 %x to i16, !dbg !77
  br label %overflow.throwing.end, !dbg !77

upper.bound.overflow:                             ; preds = %lower.bound.ok
  call void @"rt$CreateOverflowException_msg.cold.$const_cjstring.aYP1u+BpQmo"(), !dbg !77
  unreachable, !dbg !77

lower.bound.overflow:                             ; preds = %bb0
  call void @"rt$CreateOverflowException_msg.cold.$const_cjstring.fu-iD9NqonN"(), !dbg !77
  unreachable, !dbg !77

overflow.throwing.end:                            ; preds = %upper.bound.ok
  store i16 %sextortrunc, ptr %alloca, align 2
  %0 = load i16, ptr %alloca, align 2, !dbg !77
  ret i16 %0, !dbg !77
}

; Function Attrs: cold minsize noinline noreturn optsize
define internal void @"rt$CreateOverflowException_msg.cold.$const_cjstring.fu-iD9NqonN"() #11 gc "cangjie" personality ptr @"__cj_personality_v0$" {
allocas:
  %string.literal = alloca %"record.std.core:String", align 8
  call void @llvm.cj.memset.p0(ptr align 8 %string.literal, i8 0, i64 16, i1 false)
  br label %entry

entry:                                            ; preds = %allocas
  %0 = call ptr addrspace(1) @llvm.cj.gcread.static.ref(ptr @.cjstring.backing)
  %1 = getelementptr inbounds nuw %"record.std.core:String", ptr %string.literal, i32 0, i32 0
  store ptr addrspace(1) %0, ptr %1, align 8
  %2 = load i32, ptr getelementptr inbounds nuw (%"record.std.core:String", ptr @"$const_cjstring.fu-iD9NqonN", i32 0, i32 1), align 1
  %3 = getelementptr inbounds nuw %"record.std.core:String", ptr %string.literal, i32 0, i32 1
  store i32 %2, ptr %3, align 8
  %4 = getelementptr inbounds nuw %"record.std.core:String", ptr %string.literal, i32 0, i32 2
  store i32 40, ptr %4, align 4
  %exception = call ptr addrspace(1) @"rt$CreateOverflowException_msg"(ptr %string.literal)
  call void @llvm.cj.throw.exception(ptr addrspace(1) %exception) #25
  unreachable
}

; Function Attrs: cold minsize noinline noreturn optsize
define internal void @"rt$CreateOverflowException_msg.cold.$const_cjstring.aYP1u+BpQmo"() #11 gc "cangjie" personality ptr @"__cj_personality_v0$" {
allocas:
  %string.literal = alloca %"record.std.core:String", align 8
  call void @llvm.cj.memset.p0(ptr align 8 %string.literal, i8 0, i64 16, i1 false)
  br label %entry

entry:                                            ; preds = %allocas
  %0 = call ptr addrspace(1) @llvm.cj.gcread.static.ref(ptr @.cjstring.backing)
  %1 = getelementptr inbounds nuw %"record.std.core:String", ptr %string.literal, i32 0, i32 0
  store ptr addrspace(1) %0, ptr %1, align 8
  %2 = load i32, ptr getelementptr inbounds nuw (%"record.std.core:String", ptr @"$const_cjstring.aYP1u+BpQmo", i32 0, i32 1), align 1
  %3 = getelementptr inbounds nuw %"record.std.core:String", ptr %string.literal, i32 0, i32 1
  store i32 %2, ptr %3, align 8
  %4 = getelementptr inbounds nuw %"record.std.core:String", ptr %string.literal, i32 0, i32 2
  store i32 43, ptr %4, align 4
  %exception = call ptr addrspace(1) @"rt$CreateOverflowException_msg"(ptr %string.literal)
  call void @llvm.cj.throw.exception(ptr addrspace(1) %exception) #25
  unreachable
}

; Function Attrs: inlinehint
define noundef i32 @_CN7checked4sumUHjj(i32 noundef %x, i32 noundef %y) #8 gc "cangjie" personality ptr @"__cj_personality_v0$" !dbg !79 !ReflectionFunc !46 {
allocas:
  %alloca = alloca i32, align 4
  br label %bb0

bb0:                                              ; preds = %allocas
  %add.overflow = call { i32, i1 } @llvm.uadd.with.overflow.i32(i32 %x, i32 %y), !dbg !80
  %0 = extractvalue { i32, i1 } %add.overflow, 1, !dbg !80
  %1 = call i1 @llvm.expect.i1(i1 %0, i1 false), !dbg !80
  br i1 %1, label %overflow, label %normal, !dbg !80, !prof !66

normal:                                           ; preds = %bb0
  %2 = extractvalue { i32, i1 } %add.overflow, 0, !dbg !80
  store i32 %2, ptr %alloca, align 4
  %3 = load i32, ptr %alloca, align 4, !dbg !80
  ret i32 %3, !dbg !80

overflow:                                         ; preds = %bb0
  call void @"rt$CreateOverflowException_msg.cold.$const_cjstring.ciQh56PO1Hn"(), !dbg !80
  unreachable, !dbg !80
}

; Function Attrs: nocallback nocreateundeforpoison nofree nosync nounwind speculatable willreturn memory(none)
declare { i32, i1 } @llvm.uadd.with.overflow.i32(i32, i32) #9

; Function Attrs: noinline
define ptr @_CGP7checkedir2Hv(ptr %param) #15 gc "cangjie" personality ptr @"__cj_personality_v0$" {
allocas:
  %macro.reset.original.exception = alloca ptr addrspace(1), align 8
  store ptr addrspace(1) null, ptr %macro.reset.original.exception, align 8
  br label %entry

entry:                                            ; preds = %allocas
  invoke void @checked.cjstring.materialize.0()
          to label %normalDest unwind label %reset.catch

normalDest:                                       ; preds = %entry
  invoke void @_CGP7checkedifHv()
          to label %normalDest1 unwind label %reset.catch

normalDest1:                                      ; preds = %normalDest
  invoke void @_CGP7checkedilHv()
          to label %normalDest2 unwind label %reset.catch

normalDest2:                                      ; preds = %normalDest1
  invoke void @_CGP7checkediiHv()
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
  %15 = call ptr asm sideeffect "", "=r,0"(ptr addrspace(1) %14) #26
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
  call void @llvm.cj.throw.exception(ptr addrspace(1) %26) #25
  unreachable

reset.export.status.2:                            ; preds = %reset.error.not.reported
  %27 = getelementptr inbounds nuw %struct.macro.reset.v2, ptr %param, i32 0, i32 0
  %28 = load ptr, ptr %27, align 1
  %29 = getelementptr inbounds nuw %struct.macro.reset.v2, ptr %param, i32 0, i32 1
  %30 = load ptr, ptr %29, align 1
  %31 = call i32 @wrapper.reset.notify.v2(ptr %28, ptr %30, i32 4, ptr null, i64 0, ptr @.macro.reset.v2.failure.1, i64 60)
  %32 = load ptr addrspace(1), ptr %macro.reset.original.exception, align 8
  call void @llvm.cj.throw.exception(ptr addrspace(1) %32) #25
  unreachable

reset.export.status.3:                            ; preds = %reset.error.not.reported
  %33 = getelementptr inbounds nuw %struct.macro.reset.v2, ptr %param, i32 0, i32 0
  %34 = load ptr, ptr %33, align 1
  %35 = getelementptr inbounds nuw %struct.macro.reset.v2, ptr %param, i32 0, i32 1
  %36 = load ptr, ptr %35, align 1
  %37 = call i32 @wrapper.reset.notify.v2(ptr %34, ptr %36, i32 4, ptr null, i64 0, ptr @.macro.reset.v2.failure.2, i64 60)
  %38 = load ptr addrspace(1), ptr %macro.reset.original.exception, align 8
  call void @llvm.cj.throw.exception(ptr addrspace(1) %38) #25
  unreachable

reset.export.status.4:                            ; preds = %reset.error.not.reported
  %39 = getelementptr inbounds nuw %struct.macro.reset.v2, ptr %param, i32 0, i32 0
  %40 = load ptr, ptr %39, align 1
  %41 = getelementptr inbounds nuw %struct.macro.reset.v2, ptr %param, i32 0, i32 1
  %42 = load ptr, ptr %41, align 1
  %43 = call i32 @wrapper.reset.notify.v2(ptr %40, ptr %42, i32 3, ptr null, i64 0, ptr @.macro.reset.v2.failure.3, i64 60)
  %44 = load ptr addrspace(1), ptr %macro.reset.original.exception, align 8
  call void @llvm.cj.throw.exception(ptr addrspace(1) %44) #25
  unreachable

reset.export.status.5:                            ; preds = %reset.error.not.reported
  %45 = getelementptr inbounds nuw %struct.macro.reset.v2, ptr %param, i32 0, i32 0
  %46 = load ptr, ptr %45, align 1
  %47 = getelementptr inbounds nuw %struct.macro.reset.v2, ptr %param, i32 0, i32 1
  %48 = load ptr, ptr %47, align 1
  %49 = call i32 @wrapper.reset.notify.v2(ptr %46, ptr %48, i32 4, ptr null, i64 0, ptr @.macro.reset.v2.failure.4, i64 60)
  %50 = load ptr addrspace(1), ptr %macro.reset.original.exception, align 8
  call void @llvm.cj.throw.exception(ptr addrspace(1) %50) #25
  unreachable

reset.export.unknown.status:                      ; preds = %reset.error.not.reported
  %51 = getelementptr inbounds nuw %struct.macro.reset.v2, ptr %param, i32 0, i32 0
  %52 = load ptr, ptr %51, align 1
  %53 = getelementptr inbounds nuw %struct.macro.reset.v2, ptr %param, i32 0, i32 1
  %54 = load ptr, ptr %53, align 1
  %55 = call i32 @wrapper.reset.notify.v2(ptr %52, ptr %54, i32 4, ptr null, i64 0, ptr @.macro.reset.v2.failure.5, i64 98)
  %56 = load ptr addrspace(1), ptr %macro.reset.original.exception, align 8
  call void @llvm.cj.throw.exception(ptr addrspace(1) %56) #25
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
  call void @llvm.cj.throw.exception(ptr addrspace(1) %62) #25
  unreachable
}

; Function Attrs: noinline
define void @_CGP7checkedifHv() #15 gc "cangjie" personality ptr @"__cj_personality_v0$" {
entry:
  call void @_CGPatifHv()
  store i1 false, ptr @has_invoked_pkg_init_literal, align 8
  store i1 false, ptr @"$has_applied_pkg_init_func", align 8
  ret void
}

; Function Attrs: noinline
declare void @_CGPatifHv() #16

; Function Attrs: noinline
define private i32 @wrapper.reset.notify.v2(ptr %0, ptr %1, i32 %2, ptr %3, i64 %4, ptr %5, i64 %6) #17 {
entry:
  %7 = call i32 %0(ptr %1, i32 %2, ptr %3, i64 %4, ptr %5, i64 %6)
  ret i32 %7
}

; Function Attrs: nounwind
declare ptr @llvm.cj.get.exception.wrapper() #6

; Function Attrs: nounwind
declare ptr addrspace(1) @llvm.cj.post.throw.exception(ptr) #6

declare noundef i32 @_CNat20reportResetFailureV1HCNat3AnyEPhPuPu(ptr addrspace(1), ptr, ptr, ptr) #18 gc "cangjie"

declare ptr @_CN6rt_obj18rtObjGetTypeForAnyHPu(ptr) #19 gc "cangjie"

declare ptr @_CN6rt_obj16rtObjGetTypeNameHPu(ptr) #19 gc "cangjie"

declare i32 @CJ_MCC_PackageInitBegin(ptr, ptr, i32, ptr) #20

; Function Attrs: nounwind
declare void @CJ_MCC_PackageInitComplete(ptr) #21

; Function Attrs: nounwind
declare void @CJ_MCC_PackageInitFail(ptr, i32) #21

; Function Attrs: noreturn nounwind
declare void @CJ_MCC_PackageInitAbort(ptr, ptr, i32, i32) #22

declare ptr addrspace(1) @llvm.cj.malloc.array(ptr, i64, i64)

; Function Attrs: nocallback nofree nosync nounwind willreturn memory(argmem: readwrite)
declare void @llvm.memcpy.p1.p0.i64(ptr addrspace(1) noalias writeonly captures(none), ptr noalias readonly captures(none), i64, i1 immarg) #23

; Function Attrs: nounwind willreturn memory(argmem: readwrite)
declare void @llvm.cj.gcwrite.static.ref(ptr addrspace(1), ptr captures(none)) #24

attributes #0 = { "CJGlobalValue" }
attributes #1 = { "cjstring_literal" }
attributes #2 = { "CFileKlass" "NotModifiableClass" }
attributes #3 = { "CJTypeName" }
attributes #4 = { minsize noinline optsize "frame-pointer"="all" "no-realign-stack" }
attributes #5 = { minsize optsize "frame-pointer"="all" "no-realign-stack" }
attributes #6 = { nounwind }
attributes #7 = { minsize noinline optsize "cj.string.materialize" "frame-pointer"="all" "no-realign-stack" }
attributes #8 = { inlinehint "frame-pointer"="all" "no-realign-stack" }
attributes #9 = { nocallback nocreateundeforpoison nofree nosync nounwind speculatable willreturn memory(none) }
attributes #10 = { nocallback nofree nosync nounwind willreturn memory(none) }
attributes #11 = { cold minsize noinline noreturn optsize "frame-pointer"="all" "no-realign-stack" }
attributes #12 = { nounwind willreturn memory(argmem: read) }
attributes #13 = { noinline "cj.exception.factory" "frame-pointer"="all" "no-realign-stack" }
attributes #14 = { nounwind willreturn memory(argmem: write) }
attributes #15 = { noinline "frame-pointer"="all" "no-realign-stack" }
attributes #16 = { noinline }
attributes #17 = { noinline "cj2c" }
attributes #18 = { "frame-pointer"="all" "no-realign-stack" }
attributes #19 = { "frame-pointer"="all" "gc-leaf-function" "no-realign-stack" }
attributes #20 = { "cj-runtime" }
attributes #21 = { nounwind "cj-runtime" }
attributes #22 = { noreturn nounwind "cj-runtime" }
attributes #23 = { nocallback nofree nosync nounwind willreturn memory(argmem: readwrite) }
attributes #24 = { nounwind willreturn memory(argmem: readwrite) }
attributes #25 = { cold }
attributes #26 = { "gc-leaf-function" }

!llvm.module.flags = !{!9, !10, !11, !12, !13, !14, !15}
!llvm.dbg.cu = !{!16}
!pkg_init_func = !{!18}
!pkg_info = !{!19}
!functions = !{!20, !27, !31, !35, !39, !43, !46}
!global_variables = !{}

!0 = !{!"b"}
!1 = !{%ArrayLayout.UInt8 undef}
!2 = !{%UInt8.Type undef}
!3 = !{%Int8.Type undef}
!4 = !{%UInt16.Type undef}
!5 = !{%Int32.Type undef}
!6 = !{%Int16.Type undef}
!7 = !{%Int64.Type undef}
!8 = !{%UInt32.Type undef}
!9 = !{i32 2, !"CJBC", i32 1}
!10 = !{i32 2, !"Cangjie_OPT", i32 0}
!11 = !{i32 2, !"CJ.CangjieRuntimeABI", i32 1}
!12 = !{i32 2, !"CJ.NativeRuntimeABI", i32 1}
!13 = !{i32 2, !"RtLibUseGOT", i32 1}
!14 = !{i32 2, !"Debug Info Version", i32 3}
!15 = !{i32 2, !"Dwarf Version", i32 4}
!16 = distinct !DICompileUnit(language: DW_LANG_C_plus_plus_14, file: !17, producer: "Cangjie Compiler", isOptimized: false, runtimeVersion: 0, emissionKind: FullDebug, splitDebugInlining: false)
!17 = !DIFile(filename: "0-checked", directory: ".")
!18 = !{!"_CGP7checkediiHv"}
!19 = !{i32 1, !"", !"checked", !"checked", !"checked_checked", !""}
!20 = !{!"mul", !"Int8.ti", !"_CN7checked3mulHaa", !21, !25, !26}
!21 = !{!22, !24}
!22 = !{!"x", !"Int8.ti", !23}
!23 = !{!"reflectVersion1", !"none"}
!24 = !{!"y", !"Int8.ti", !23}
!25 = !{}
!26 = !{!"public", !"reflectVersion1", !"none"}
!27 = !{!"sub", !"UInt16.ti", !"_CN7checked3subHtt", !28, !25, !26}
!28 = !{!29, !30}
!29 = !{!"x", !"UInt16.ti", !23}
!30 = !{!"y", !"UInt16.ti", !23}
!31 = !{!"sum", !"Int32.ti", !"_CN7checked3sumHii", !32, !25, !26}
!32 = !{!33, !34}
!33 = !{!"x", !"Int32.ti", !23}
!34 = !{!"y", !"Int32.ti", !23}
!35 = !{!"diff", !"Int16.ti", !"_CN7checked4diffHss", !36, !25, !26}
!36 = !{!37, !38}
!37 = !{!"x", !"Int16.ti", !23}
!38 = !{!"y", !"Int16.ti", !23}
!39 = !{!"mulU", !"UInt8.ti", !"_CN7checked4mulUHhh", !40, !25, !26}
!40 = !{!41, !42}
!41 = !{!"x", !"UInt8.ti", !23}
!42 = !{!"y", !"UInt8.ti", !23}
!43 = !{!"size", !"Int16.ti", !"_CN7checked4sizeHl", !44, !25, !26}
!44 = !{!45}
!45 = !{!"x", !"Int64.ti", !23}
!46 = !{!"sumU", !"UInt32.ti", !"_CN7checked4sumUHjj", !47, !25, !26}
!47 = !{!48, !49}
!48 = !{!"x", !"UInt32.ti", !23}
!49 = !{!"y", !"UInt32.ti", !23}
!50 = distinct !DISubprogram(scope: !52, file: !51, type: !53, flags: DIFlagArtificial | DIFlagPrototyped, spFlags: DISPFlagDefinition, unit: !16)
!51 = !DIFile(filename: "", directory: "")
!52 = !DINamespace(name: "checked", scope: null)
!53 = !DISubroutineType(types: !25)
!54 = !DILocation(line: 0, scope: !50, isImplicitCode: true)
!55 = distinct !DISubprogram(scope: !52, file: !51, type: !53, flags: DIFlagArtificial | DIFlagPrototyped, spFlags: DISPFlagDefinition, unit: !16)
!56 = !DILocation(line: 0, scope: !55, isImplicitCode: true)
!57 = distinct !DISubprogram(scope: !52, file: !51, type: !53, flags: DIFlagArtificial | DIFlagPrototyped, spFlags: DISPFlagDefinition, unit: !16)
!58 = !DILocation(line: 0, scope: !57)
!59 = !DILocation(line: 0, scope: !57, isImplicitCode: true)
!60 = distinct !DISubprogram(scope: !52, file: !51, type: !53, flags: DIFlagArtificial | DIFlagPrototyped, spFlags: DISPFlagDefinition, unit: !16)
!61 = !DILocation(line: 0, scope: !60)
!62 = !DILocation(line: 0, scope: !60, isImplicitCode: true)
!63 = distinct !DISubprogram(scope: !52, file: !64, line: 4, type: !53, scopeLine: 4, flags: DIFlagPrototyped, spFlags: DISPFlagDefinition, unit: !16)
!64 = !DIFile(filename: "checked.cj", directory: "/tmp/wave29_step_abc/chir_to_llvm_tv/compile-071nordb")
!65 = !DILocation(line: 4, column: 43, scope: !63)
!66 = !{!"branch_weights", i32 1, i32 2000}
!67 = !{i32 0, %"record.std.core:String" undef}
!68 = distinct !DISubprogram(scope: !52, file: !64, line: 3, type: !53, scopeLine: 3, flags: DIFlagPrototyped, spFlags: DISPFlagDefinition, unit: !16)
!69 = !DILocation(line: 3, column: 49, scope: !68)
!70 = distinct !DISubprogram(scope: !52, file: !64, line: 2, type: !53, scopeLine: 2, flags: DIFlagPrototyped, spFlags: DISPFlagDefinition, unit: !16)
!71 = !DILocation(line: 2, column: 46, scope: !70)
!72 = distinct !DISubprogram(scope: !52, file: !64, line: 7, type: !53, scopeLine: 7, flags: DIFlagPrototyped, spFlags: DISPFlagDefinition, unit: !16)
!73 = !DILocation(line: 7, column: 47, scope: !72)
!74 = distinct !DISubprogram(scope: !52, file: !64, line: 8, type: !53, scopeLine: 8, flags: DIFlagPrototyped, spFlags: DISPFlagDefinition, unit: !16)
!75 = !DILocation(line: 8, column: 47, scope: !74)
!76 = distinct !DISubprogram(scope: !52, file: !64, line: 5, type: !53, scopeLine: 5, flags: DIFlagPrototyped, spFlags: DISPFlagDefinition, unit: !16)
!77 = !DILocation(line: 5, column: 37, scope: !76)
!78 = !{!"branch_weights", i32 2000, i32 1}
!79 = distinct !DISubprogram(scope: !52, file: !64, line: 6, type: !53, scopeLine: 6, flags: DIFlagPrototyped, spFlags: DISPFlagDefinition, unit: !16)
!80 = !DILocation(line: 6, column: 50, scope: !79)
