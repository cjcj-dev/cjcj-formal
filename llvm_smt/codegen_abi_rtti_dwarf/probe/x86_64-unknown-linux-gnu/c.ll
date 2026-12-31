; ModuleID = 'abi.c'
source_filename = "abi.c"
target datalayout = "e-m:e-p270:32:32-p271:32:32-p272:64:64-i64:64-i128:128-f80:128-n8:16:32:64-S128"
target triple = "x86_64-unknown-linux-gnu"

%struct.Mixed = type { double, i32 }
%struct.Triple = type { double, double, double }
%struct.Small = type { i8, i8, i8 }
%struct.BigAlign = type { i8, [15 x i8] }
%struct.Misaligned = type <{ i8, i64 }>
%struct.Duo = type { i64, i64 }

; Function Attrs: noinline nounwind optnone uwtable
define dso_local { double, i32 } @probeMix(double %0, i32 %1) #0 {
  %3 = alloca %struct.Mixed, align 8
  %4 = alloca %struct.Mixed, align 8
  %5 = getelementptr inbounds nuw { double, i32 }, ptr %4, i32 0, i32 0
  store double %0, ptr %5, align 8
  %6 = getelementptr inbounds nuw { double, i32 }, ptr %4, i32 0, i32 1
  store i32 %1, ptr %6, align 8
  call void @llvm.memcpy.p0.p0.i64(ptr align 8 %3, ptr align 8 %4, i64 16, i1 false)
  %7 = load { double, i32 }, ptr %3, align 8
  ret { double, i32 } %7
}

; Function Attrs: nocallback nofree nosync nounwind willreturn memory(argmem: readwrite)
declare void @llvm.memcpy.p0.p0.i64(ptr noalias writeonly captures(none), ptr noalias readonly captures(none), i64, i1 immarg) #1

; Function Attrs: noinline nounwind optnone uwtable
define dso_local void @probeHfa(ptr dead_on_unwind noalias writable sret(%struct.Triple) align 8 %0, ptr noundef byval(%struct.Triple) align 8 %1) #0 {
  call void @llvm.memcpy.p0.p0.i64(ptr align 8 %0, ptr align 8 %1, i64 24, i1 false)
  ret void
}

; Function Attrs: noinline nounwind optnone uwtable
define dso_local i24 @probeOdd(i24 %0) #0 {
  %2 = alloca %struct.Small, align 1
  %3 = alloca %struct.Small, align 1
  %4 = alloca i24, align 4
  store i24 %0, ptr %3, align 1
  call void @llvm.memcpy.p0.p0.i64(ptr align 1 %2, ptr align 1 %3, i64 3, i1 false)
  call void @llvm.memcpy.p0.p0.i64(ptr align 4 %4, ptr align 1 %2, i64 3, i1 false)
  %5 = load i24, ptr %4, align 4
  ret i24 %5
}

; Function Attrs: noinline nounwind optnone uwtable
define dso_local i8 @probeAlign(i8 %0) #0 {
  %2 = alloca %struct.BigAlign, align 16
  %3 = alloca %struct.BigAlign, align 16
  %4 = getelementptr inbounds nuw %struct.BigAlign, ptr %3, i32 0, i32 0
  store i8 %0, ptr %4, align 16
  call void @llvm.memcpy.p0.p0.i64(ptr align 16 %2, ptr align 16 %3, i64 16, i1 false)
  %5 = getelementptr inbounds nuw %struct.BigAlign, ptr %2, i32 0, i32 0
  %6 = load i8, ptr %5, align 16
  ret i8 %6
}

; Function Attrs: noinline nounwind optnone uwtable
define dso_local void @probePack(ptr dead_on_unwind noalias writable sret(%struct.Misaligned) align 1 %0, ptr noundef byval(%struct.Misaligned) align 8 %1) #0 {
  call void @llvm.memcpy.p0.p0.i64(ptr align 1 %0, ptr align 8 %1, i64 9, i1 false)
  ret void
}

; Function Attrs: noinline nounwind optnone uwtable
define dso_local { i64, i64 } @probeDuo(i64 %0, i64 %1) #0 {
  %3 = alloca %struct.Duo, align 8
  %4 = alloca %struct.Duo, align 8
  %5 = getelementptr inbounds nuw { i64, i64 }, ptr %4, i32 0, i32 0
  store i64 %0, ptr %5, align 8
  %6 = getelementptr inbounds nuw { i64, i64 }, ptr %4, i32 0, i32 1
  store i64 %1, ptr %6, align 8
  call void @llvm.memcpy.p0.p0.i64(ptr align 8 %3, ptr align 8 %4, i64 16, i1 false)
  %7 = load { i64, i64 }, ptr %3, align 8
  ret { i64, i64 } %7
}

; Function Attrs: noinline nounwind optnone uwtable
define dso_local signext i8 @probeExt(i8 noundef signext %0, i16 noundef zeroext %1, i1 noundef zeroext %2) #0 {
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
define dso_local void @probeSpill(i64 noundef %0, i64 noundef %1, i64 noundef %2, i64 noundef %3, i64 noundef %4, ptr noundef byval(%struct.Duo) align 8 %5, i64 noundef %6) #0 {
  %8 = alloca i64, align 8
  %9 = alloca i64, align 8
  %10 = alloca i64, align 8
  %11 = alloca i64, align 8
  %12 = alloca i64, align 8
  %13 = alloca i64, align 8
  store i64 %0, ptr %8, align 8
  store i64 %1, ptr %9, align 8
  store i64 %2, ptr %10, align 8
  store i64 %3, ptr %11, align 8
  store i64 %4, ptr %12, align 8
  store i64 %6, ptr %13, align 8
  ret void
}

attributes #0 = { noinline nounwind optnone uwtable "frame-pointer"="all" "min-legal-vector-width"="0" "no-trapping-math"="true" "stack-protector-buffer-size"="8" "target-cpu"="x86-64" "target-features"="+cmov,+cx8,+fxsr,+mmx,+sse,+sse2,+x87" "tune-cpu"="generic" }
attributes #1 = { nocallback nofree nosync nounwind willreturn memory(argmem: readwrite) }

!llvm.module.flags = !{!0, !1, !2, !3}
!llvm.ident = !{!4}

!0 = !{i32 8, !"PIC Level", i32 2}
!1 = !{i32 7, !"PIE Level", i32 2}
!2 = !{i32 7, !"uwtable", i32 2}
!3 = !{i32 7, !"frame-pointer", i32 2}
!4 = !{!"clang version 23.1.8 (https://github.com/cjcj-dev/cjcj-llvm.git cf1391b47bedf8b667f5c9c71285f6394c250ee7)"}
