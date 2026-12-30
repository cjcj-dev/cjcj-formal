; try { may_throw(x) } finally { cleanup() }
; @src duplicates the cleanup on the normal and unwind paths (codegen shape, as in
; EmitCjStringLiteralIR.cj cache.unwind: landingpad cleanup, plain call, resume).
; @tgt shares one cleanup block; the pad still dominates the resume, and every exit
; runs @cleanup exactly once.
target triple = "x86_64-unknown-linux-gnu"

declare i32 @"__cj_personality_v0$"(...)
declare i32 @may_throw(i32)
declare void @cleanup() nounwind

define i32 @src(i32 %x) personality ptr @"__cj_personality_v0$" {
entry:
  %v = invoke i32 @may_throw(i32 %x) to label %normal unwind label %lpad

normal:
  call void @cleanup()
  ret i32 %v

lpad:
  %lp = landingpad { ptr, i32 }
          cleanup
  call void @cleanup()
  resume { ptr, i32 } %lp
}

define i32 @tgt(i32 %x) personality ptr @"__cj_personality_v0$" {
entry:
  %v = invoke i32 @may_throw(i32 %x) to label %finally unwind label %lpad

lpad:
  %lp = landingpad { ptr, i32 }
          cleanup
  br label %finally

finally:
  %exc = phi { ptr, i32 } [ zeroinitializer, %entry ], [ %lp, %lpad ]
  %ret = phi i32 [ %v, %entry ], [ 0, %lpad ]
  %unwinding = phi i1 [ false, %entry ], [ true, %lpad ]
  call void @cleanup()
  br i1 %unwinding, label %rethrow, label %exit

rethrow:
  resume { ptr, i32 } %exc

exit:
  ret i32 %ret
}
