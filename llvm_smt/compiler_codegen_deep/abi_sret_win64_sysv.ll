; C ABI coercion of @C struct Outer { a: Int32; b: @C[align: 8] struct Inner { x: Int32 } }
; (size 16, data at offsets 0 and 8) and of a 3-byte record.
; @src is the value semantics, @tgt the ABI-correct lowering:
;   SysV:  Outer travels as { i64, i32 }, so element 1 sits at offset 8.
;   Win64: 3 is not in {1,2,4,8}, so the 3-byte record is returned through sret.
; @tgt_bug is the pair chosen by ArenaCGCFunctionType.cj, { i32, i32 }: element 1 sits at
; offset 4 and %x is lost. It is a negative control and must NOT refine @src.
; %outer spells the alignment padding out; only the offsets matter here.
target triple = "x86_64-unknown-linux-gnu"

%outer = type { i32, [4 x i8], i32, [4 x i8] }
%rgb = type { i8, i8, i8 }

define i32 @src(i32 %a, i32 %x, i8 %r) {
  %z = zext i8 %r to i32
  %s = xor i32 %a, %x
  %v = add i32 %s, %z
  ret i32 %v
}

define internal { i64, i32 } @sysv_make(i32 %a, i32 %x) {
  %m = alloca %outer, align 8
  store %outer zeroinitializer, ptr %m, align 8
  store i32 %a, ptr %m, align 8
  %p = getelementptr inbounds i8, ptr %m, i64 8
  store i32 %x, ptr %p, align 8
  %lo = load i64, ptr %m, align 8
  %hi = load i32, ptr %p, align 8
  %r0 = insertvalue { i64, i32 } undef, i64 %lo, 0
  %r1 = insertvalue { i64, i32 } %r0, i32 %hi, 1
  ret { i64, i32 } %r1
}

define internal void @win64_make(ptr noalias sret(%rgb) align 1 %out, i8 %r) {
  store %rgb zeroinitializer, ptr %out, align 1
  %p = getelementptr inbounds %rgb, ptr %out, i64 0, i32 2
  store i8 %r, ptr %p, align 1
  ret void
}

define i32 @tgt(i32 %a, i32 %x, i8 %r) {
  %m = alloca %outer, align 8
  %c = alloca %rgb, align 1
  %pair = call { i64, i32 } @sysv_make(i32 %a, i32 %x)
  store { i64, i32 } %pair, ptr %m, align 8
  %av = load i32, ptr %m, align 8
  %p = getelementptr inbounds i8, ptr %m, i64 8
  %xv = load i32, ptr %p, align 8
  call void @win64_make(ptr sret(%rgb) align 1 %c, i8 %r)
  %q = getelementptr inbounds %rgb, ptr %c, i64 0, i32 2
  %rv = load i8, ptr %q, align 1
  %z = zext i8 %rv to i32
  %s = xor i32 %av, %xv
  %v = add i32 %s, %z
  ret i32 %v
}

define i32 @tgt_bug(i32 %a, i32 %x, i8 %r) {
  %m = alloca %outer, align 8
  %n = alloca %outer, align 8
  store %outer zeroinitializer, ptr %m, align 8
  store %outer zeroinitializer, ptr %n, align 8
  store i32 %a, ptr %m, align 8
  %p = getelementptr inbounds i8, ptr %m, i64 8
  store i32 %x, ptr %p, align 8
  %pair = load { i32, i32 }, ptr %m, align 8
  store { i32, i32 } %pair, ptr %n, align 8
  %av = load i32, ptr %n, align 8
  %q = getelementptr inbounds i8, ptr %n, i64 8
  %xv = load i32, ptr %q, align 8
  %z = zext i8 %r to i32
  %s = xor i32 %av, %xv
  %v = add i32 %s, %z
  ret i32 %v
}
