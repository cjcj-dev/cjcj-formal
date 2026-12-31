declare void @callee(ptr)
declare void @llvm.experimental.stackmap(i64, i32, ...)
declare token @llvm.experimental.gc.statepoint.p0(i64, i32, ptr, i32, i32, ...)
define void @standard() {
  %a = alloca i64
  call void (i64, i32, ...) @llvm.experimental.stackmap(i64 7, i32 0, ptr %a, i64 42, i64 4294967297)
  ret void
}
define void @managed() "frame-pointer"="all" gc "cangjie" {
  %a = alloca {ptr addrspace(1), [161 x ptr], ptr addrspace(1)}, align 8
  %last = getelementptr i8, ptr %a, i64 1296
  store volatile ptr addrspace(1) null, ptr %a, align 8
  store volatile ptr addrspace(1) null, ptr %last, align 8
  call token (i64, i32, ptr, i32, i32, ...) @llvm.experimental.gc.statepoint.p0(i64 0, i32 0, ptr elementtype(void (ptr)) @callee, i32 1, i32 0, ptr %a, i32 0, i32 0) ["struct-live"(ptr %a)]
  ret void
}
