declare void @moving()
declare token @llvm.cj.gc.statepoint(i64, i32, ptr, i32, i32, ...)
declare ptr addrspace(1) @llvm.cj.gc.relocate.p1(token, i32, i32)
define ptr addrspace(1) @root(ptr addrspace(1) %obj, i64 %i) gc "cangjie" {
 %d = getelementptr i8, ptr addrspace(1) %obj, i64 %i
 %sp = call token (i64, i32, ptr, i32, i32, ...) @llvm.cj.gc.statepoint(i64 0, i32 0, ptr elementtype(void ()) @moving, i32 0, i32 0) ["gc-live"(ptr addrspace(1) %obj, ptr addrspace(1) %d)]
 %r = call ptr addrspace(1) @llvm.cj.gc.relocate.p1(token %sp, i32 0, i32 1)
 ret ptr addrspace(1) %r
}
