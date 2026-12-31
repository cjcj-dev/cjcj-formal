; ModuleID = 'abi.c'
source_filename = "abi.c"
target datalayout = "e-m:e-p270:32:32-p271:32:32-p272:64:64-i8:8:32-i16:16:32-i64:64-i128:128-n32:64-S128-Fn32"
target triple = "aarch64-unknown-linux-gnu"

%struct.Mixed = type { double, i32 }
%struct.Triple = type { double, double, double }
%struct.Small = type { i8, i8, i8 }
%struct.BigAlign = type { i8, [15 x i8] }
%struct.Misaligned = type <{ i8, i64 }>
%struct.Duo = type { i64, i64 }

; Function Attrs: noinline nounwind optnone uwtable
define dso_local [2 x i64] @probeMix([2 x i64] %0) #0 {
  %2 = alloca %struct.Mixed, align 8
  %3 = alloca %struct.Mixed, align 8
  store [2 x i64] %0, ptr %3, align 8
  call void @llvm.memcpy.p0.p0.i64(ptr align 8 %2, ptr align 8 %3, i64 16, i1 false)
  %4 = load [2 x i64], ptr %2, align 8
  ret [2 x i64] %4
}

; Function Attrs: nocallback nofree nosync nounwind willreturn memory(argmem: readwrite)
declare void @llvm.memcpy.p0.p0.i64(ptr noalias writeonly captures(none), ptr noalias readonly captures(none), i64, i1 immarg) #1

; Function Attrs: noinline nounwind optnone uwtable
define dso_local %struct.Triple @probeHfa([3 x double] alignstack(8) %0) #0 {
  %2 = alloca %struct.Triple, align 8
  %3 = alloca %struct.Triple, align 8
  store [3 x double] %0, ptr %3, align 8
  call void @llvm.memcpy.p0.p0.i64(ptr align 8 %2, ptr align 8 %3, i64 24, i1 false)
  %4 = load %struct.Triple, ptr %2, align 8
  ret %struct.Triple %4
}

; Function Attrs: noinline nounwind optnone uwtable
define dso_local i24 @probeOdd(i64 %0) #0 {
  %2 = alloca %struct.Small, align 1
  %3 = alloca %struct.Small, align 1
  %4 = alloca i24, align 4
  %5 = trunc i64 %0 to i24
  store i24 %5, ptr %3, align 1
  call void @llvm.memcpy.p0.p0.i64(ptr align 1 %2, ptr align 1 %3, i64 3, i1 false)
  call void @llvm.memcpy.p0.p0.i64(ptr align 4 %4, ptr align 1 %2, i64 3, i1 false)
  %6 = load i24, ptr %4, align 4
  ret i24 %6
}

; Function Attrs: noinline nounwind optnone uwtable
define dso_local i128 @probeAlign([2 x i64] %0) #0 {
  %2 = alloca %struct.BigAlign, align 16
  %3 = alloca %struct.BigAlign, align 16
  store [2 x i64] %0, ptr %3, align 16
  call void @llvm.memcpy.p0.p0.i64(ptr align 16 %2, ptr align 16 %3, i64 16, i1 false)
  %4 = load i128, ptr %2, align 16
  ret i128 %4
}

; Function Attrs: noinline nounwind optnone uwtable
define dso_local [2 x i64] @probePack([2 x i64] %0) #0 {
  %2 = alloca %struct.Misaligned, align 1
  %3 = alloca %struct.Misaligned, align 1
  %4 = alloca [2 x i64], align 8
  %5 = alloca [2 x i64], align 8
  store [2 x i64] %0, ptr %4, align 8
  call void @llvm.memcpy.p0.p0.i64(ptr align 1 %3, ptr align 8 %4, i64 9, i1 false)
  call void @llvm.memcpy.p0.p0.i64(ptr align 1 %2, ptr align 1 %3, i64 9, i1 false)
  call void @llvm.memcpy.p0.p0.i64(ptr align 8 %5, ptr align 1 %2, i64 9, i1 false)
  %6 = load [2 x i64], ptr %5, align 8
  ret [2 x i64] %6
}

; Function Attrs: noinline nounwind optnone uwtable
define dso_local [2 x i64] @probeDuo([2 x i64] %0) #0 {
  %2 = alloca %struct.Duo, align 8
  %3 = alloca %struct.Duo, align 8
  store [2 x i64] %0, ptr %3, align 8
  call void @llvm.memcpy.p0.p0.i64(ptr align 8 %2, ptr align 8 %3, i64 16, i1 false)
  %4 = load [2 x i64], ptr %2, align 8
  ret [2 x i64] %4
}

; Function Attrs: noinline nounwind optnone uwtable
define dso_local i8 @probeExt(i8 noundef %0, i16 noundef %1, i1 noundef %2) #0 {
  %4 = alloca i8, align 1
  %5 = alloca i16, align 2
  %6 = alloca i8, align 1
  store i8 %0, ptr %4, align 1
  store i16 %1, ptr %5, align 2
  %7 = zext i1 %2 to i8
  store i8 %7, ptr %6, align 1
  %8 = load i8, ptr %4, align 1
  ret i8 %8
}

; Function Attrs: noinline nounwind optnone uwtable
define dso_local void @probeSpill(i64 noundef %0, i64 noundef %1, i64 noundef %2, i64 noundef %3, i64 noundef %4, [2 x i64] %5, i64 noundef %6) #0 {
  %8 = alloca %struct.Duo, align 8
  %9 = alloca i64, align 8
  %10 = alloca i64, align 8
  %11 = alloca i64, align 8
  %12 = alloca i64, align 8
  %13 = alloca i64, align 8
  %14 = alloca i64, align 8
  store [2 x i64] %5, ptr %8, align 8
  store i64 %0, ptr %9, align 8
  store i64 %1, ptr %10, align 8
  store i64 %2, ptr %11, align 8
  store i64 %3, ptr %12, align 8
  store i64 %4, ptr %13, align 8
  store i64 %6, ptr %14, align 8
  ret void
}

attributes #0 = { noinline nounwind optnone uwtable "frame-pointer"="non-leaf-no-reserve" "no-trapping-math"="true" "stack-protector-buffer-size"="8" "target-cpu"="generic" "target-features"="+fp-armv8,+neon,+outline-atomics,+v8a,-fmv" }
attributes #1 = { nocallback nofree nosync nounwind willreturn memory(argmem: readwrite) }

!llvm.module.flags = !{!0, !1, !2, !3, !4, !5, !6, !7, !8, !9}
!llvm.ident = !{!10}

!0 = !{i32 1, !"ptrauth-elf-got", i32 0}
!1 = !{i32 1, !"ptrauth-init-fini", i32 0}
!2 = !{i32 1, !"ptrauth-init-fini-address-discrimination", i32 0}
!3 = !{i32 1, !"ptrauth-sign-personality", i32 0}
!4 = !{i32 1, !"aarch64-elf-pauthabi-platform", i32 268435458}
!5 = !{i32 1, !"aarch64-elf-pauthabi-version", i32 0}
!6 = !{i32 8, !"PIC Level", i32 2}
!7 = !{i32 7, !"PIE Level", i32 2}
!8 = !{i32 7, !"uwtable", i32 2}
!9 = !{i32 7, !"frame-pointer", i32 4}
!10 = !{!"clang version 23.1.8 (https://github.com/cjcj-dev/cjcj-llvm.git cf1391b47bedf8b667f5c9c71285f6394c250ee7)"}
