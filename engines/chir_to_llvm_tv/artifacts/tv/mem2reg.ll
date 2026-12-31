; ModuleID = 'final.ll'
source_filename = "0-tv"
target datalayout = "e-m:e-i64:64-i128:128-f80:128-n8:16:32:64-S128"
target triple = "x86_64-unknown-linux-gnu"

%TypeInfo = type { ptr, i8, i8, i16, i32, ptr, i32, i8, i8, i16, ptr, ptr, ptr, ptr, ptr, ptr, ptr, ptr }
%"record.tv:Leaf" = type { i8, i64, i16 }
%"record.tv:Tree" = type { i32, %"record.tv:Leaf" }
%enum.Trivial = type { i32 }
%"ObjLayout.tv:Color:0" = type { i32 }
%Int32.Type = type { i32 }
%"ObjLayout.tv:Color:1" = type { i32 }
%"ObjLayout.tv:Color:2" = type { i32 }
%"ObjLayout.tv:Color:3" = type { i32 }
%"enum.tv:Token" = type { [12 x i8] }
%"ObjLayout.tv:Token:0" = type { i32 }
%"ObjLayout.tv:Token:1" = type { i32, i64 }
%Int64.Type = type { i64 }
%"ObjLayout.tv:Token:2" = type { i32, i16 }
%Int16.Type = type { i16 }
%TypeTemplate = type { ptr, i8, i8, i16, i16, ptr, ptr, ptr, ptr, ptr, i16 }
%Unit.Type = type {}
%"record.std.core:String" = type { ptr addrspace(1), i32, i32 }
%"ObjLayout.std.core:IndexOutOfBoundsException" = type { %"record.std.core:String", ptr addrspace(1), %"record.std.core:Array<T>", ptr addrspace(1) }
%"record.std.core:Array<T>" = type { ptr addrspace(1), i64, i64 }
%"ObjLayout.std.core:ArrayIterator<T>" = type { %"record.std.core:Array<T>", i64, i64 }
%ArrayLayout.refArray = type { %ArrayBase, [0 x ptr addrspace(1)] }
%ArrayBase = type { i64 }
%"ObjLayout.std.core:IllegalArgumentException" = type { %"record.std.core:String", ptr addrspace(1), %"record.std.core:Array<T>", ptr addrspace(1) }
%ArrayLayout.UInt8 = type { %ArrayBase, [0 x i8] }
%ArrayLayout.Int64 = type { %ArrayBase, [0 x i64] }
%"ObjLayout.std.core:Exception" = type { %"record.std.core:String", ptr addrspace(1), %"record.std.core:Array<T>", ptr addrspace(1) }
%"ObjLayout.std.core:StringBuilder" = type { %"record.std.core:Array<T>", i64 }
%UInt8.Type = type { i8 }
%"ObjLayout.std.core:StackTraceElement" = type { %"record.std.core:String", %"record.std.core:String", %"record.std.core:String", i64 }
%"ObjLayout.std.core:Iterator<T>" = type {}
%"ObjLayout.std.core:Object" = type {}
%Int8.Type = type { i8 }
%UInt32.Type = type { i32 }
%UInt64.Type = type { i64 }
%"Tuple<Int8,Int64,Int32>" = type { i8, i64, i32 }
%Bool.Type = type { i1 }
%"Tuple<Int64,Int64>" = type { i64, i64 }
%UInt16.Type = type { i16 }
%"Tuple<Int8,Tuple<Int16,Int32>,Int64>" = type { i8, %"Tuple<Int16,Int32>", i64 }
%"Tuple<Int16,Int32>" = type { i16, i32 }
%"enum.std.core:Option<Int64>" = type { i1, i64 }
%enum.OptionLike.Ref = type { ptr addrspace(1), [0 x i8] }
%"enum.std.core:Option<Int32>" = type { i1, i32 }
%VArray.0a = type { [0 x i8] }
%"ObjLayout.std.core:RangeIterator<Int64>" = type { i64, i64, i64, i1 }
%"record.std.core:Range<Int64>" = type { i64, i64, i64, i1, i1, i1 }
%struct.macro.reset.v2 = type { ptr, ptr }

@"tv:Leaf.ti" = global %TypeInfo { ptr @"tv:Leaf.name", i8 22, i8 0, i16 3, i32 24, ptr null, i32 0, i8 8, i8 0, i16 -32768, ptr @"tv:Leaf.ti.offsets", ptr null, ptr null, ptr @"tv:Leaf.ti.fields", ptr null, ptr null, ptr null, ptr null }, !RelatedType !0, !Reflection !1 #0
@"tv:Tree.ti" = global %TypeInfo { ptr @"tv:Tree.name", i8 22, i8 0, i16 2, i32 32, ptr null, i32 0, i8 8, i8 0, i16 -32768, ptr @"tv:Tree.ti.offsets", ptr null, ptr null, ptr @"tv:Tree.ti.fields", ptr null, ptr null, ptr null, ptr null }, !RelatedType !16, !Reflection !17 #0
@"tv:Color.ti" = global %TypeInfo { ptr @"tv:Color.name", i8 23, i8 0, i16 1, i32 4, ptr null, i32 0, i8 4, i8 0, i16 -32768, ptr @"tv:Color.ti.offsets", ptr null, ptr null, ptr @"tv:Color.ti.fields", ptr null, ptr null, ptr null, ptr null }, !RelatedType !26, !Reflection !27 #0
@"tv:Color:0.ti" = global %TypeInfo { ptr @"tv:Color:0.name", i8 -124, i8 0, i16 1, i32 4, ptr null, i32 0, i8 4, i8 0, i16 -32768, ptr @"tv:Color:0.ti.offsets", ptr null, ptr null, ptr @"tv:Color:0.ti.fields", ptr @"tv:Color.ti", ptr null, ptr null, ptr null }, !RelatedType !35, !Reflection !36 #1
@"tv:Color:0.ti.offsets" = private unnamed_addr constant [1 x i32] zeroinitializer #2
@"tv:Color:0.name" = private unnamed_addr constant [11 x i8] c"tv:Color:0\00", align 1 #3
@Int32.ti = external global %TypeInfo, !RelatedType !38 #0
@"tv:Color:0.ti.fields" = private unnamed_addr constant [1 x ptr] [ptr @Int32.ti] #4
@"tv:Color:1.ti" = global %TypeInfo { ptr @"tv:Color:1.name", i8 -124, i8 0, i16 1, i32 4, ptr null, i32 0, i8 4, i8 0, i16 -32768, ptr @"tv:Color:1.ti.offsets", ptr null, ptr null, ptr @"tv:Color:1.ti.fields", ptr @"tv:Color.ti", ptr null, ptr null, ptr null }, !RelatedType !39, !Reflection !36 #1
@"tv:Color:1.ti.offsets" = private unnamed_addr constant [1 x i32] zeroinitializer #2
@"tv:Color:1.name" = private unnamed_addr constant [11 x i8] c"tv:Color:1\00", align 1 #3
@"tv:Color:1.ti.fields" = private unnamed_addr constant [1 x ptr] [ptr @Int32.ti] #4
@"tv:Color:2.ti" = global %TypeInfo { ptr @"tv:Color:2.name", i8 -124, i8 0, i16 1, i32 4, ptr null, i32 0, i8 4, i8 0, i16 -32768, ptr @"tv:Color:2.ti.offsets", ptr null, ptr null, ptr @"tv:Color:2.ti.fields", ptr @"tv:Color.ti", ptr null, ptr null, ptr null }, !RelatedType !40, !Reflection !36 #1
@"tv:Color:2.ti.offsets" = private unnamed_addr constant [1 x i32] zeroinitializer #2
@"tv:Color:2.name" = private unnamed_addr constant [11 x i8] c"tv:Color:2\00", align 1 #3
@"tv:Color:2.ti.fields" = private unnamed_addr constant [1 x ptr] [ptr @Int32.ti] #4
@"tv:Color:3.ti" = global %TypeInfo { ptr @"tv:Color:3.name", i8 -124, i8 0, i16 1, i32 4, ptr null, i32 0, i8 4, i8 0, i16 -32768, ptr @"tv:Color:3.ti.offsets", ptr null, ptr null, ptr @"tv:Color:3.ti.fields", ptr @"tv:Color.ti", ptr null, ptr null, ptr null }, !RelatedType !41, !Reflection !36 #1
@"tv:Color:3.ti.offsets" = private unnamed_addr constant [1 x i32] zeroinitializer #2
@"tv:Color:3.name" = private unnamed_addr constant [11 x i8] c"tv:Color:3\00", align 1 #3
@"tv:Color:3.ti.fields" = private unnamed_addr constant [1 x ptr] [ptr @Int32.ti] #4
@"tv:Token.ti" = global %TypeInfo { ptr @"tv:Token.name", i8 23, i8 0, i16 0, i32 12, ptr null, i32 0, i8 1, i8 0, i16 -32768, ptr null, ptr null, ptr null, ptr null, ptr null, ptr null, ptr null, ptr null }, !RelatedType !42, !Reflection !43 #0
@"tv:Token:0.ti" = global %TypeInfo { ptr @"tv:Token:0.name", i8 -124, i8 0, i16 1, i32 0, ptr null, i32 0, i8 1, i8 0, i16 -32768, ptr @"tv:Token:0.ti.offsets", ptr null, ptr null, ptr @"tv:Token:0.ti.fields", ptr @"tv:Token.ti", ptr null, ptr null, ptr null }, !RelatedType !50, !Reflection !36 #1
@"tv:Token:0.ti.offsets" = private unnamed_addr constant [1 x i32] zeroinitializer #2
@"tv:Token:0.name" = private unnamed_addr constant [11 x i8] c"tv:Token:0\00", align 1 #3
@"tv:Token:0.ti.fields" = private unnamed_addr constant [1 x ptr] [ptr @Int32.ti] #4
@"tv:Token:1.ti" = global %TypeInfo { ptr @"tv:Token:1.name", i8 -124, i8 0, i16 2, i32 0, ptr null, i32 0, i8 1, i8 0, i16 -32768, ptr @"tv:Token:1.ti.offsets", ptr null, ptr null, ptr @"tv:Token:1.ti.fields", ptr @"tv:Token.ti", ptr null, ptr null, ptr null }, !RelatedType !51, !Reflection !36 #1
@"tv:Token:1.ti.offsets" = private unnamed_addr constant [2 x i32] [i32 0, i32 4] #2
@"tv:Token:1.name" = private unnamed_addr constant [11 x i8] c"tv:Token:1\00", align 1 #3
@Int64.ti = external global %TypeInfo, !RelatedType !52 #0
@"tv:Token:1.ti.fields" = private unnamed_addr constant [2 x ptr] [ptr @Int32.ti, ptr @Int64.ti] #4
@"tv:Token:2.ti" = global %TypeInfo { ptr @"tv:Token:2.name", i8 -124, i8 0, i16 2, i32 0, ptr null, i32 0, i8 1, i8 0, i16 -32768, ptr @"tv:Token:2.ti.offsets", ptr null, ptr null, ptr @"tv:Token:2.ti.fields", ptr @"tv:Token.ti", ptr null, ptr null, ptr null }, !RelatedType !53, !Reflection !36 #1
@"tv:Token:2.ti.offsets" = private unnamed_addr constant [2 x i32] [i32 0, i32 4] #2
@"tv:Token:2.name" = private unnamed_addr constant [11 x i8] c"tv:Token:2\00", align 1 #3
@Int16.ti = external global %TypeInfo, !RelatedType !54 #0
@"tv:Token:2.ti.fields" = private unnamed_addr constant [2 x ptr] [ptr @Int32.ti, ptr @Int16.ti] #4
@"std.core:Option.tt" = external global %TypeTemplate
@"$has_applied_pkg_init_func" = internal global i1 false, align 8, !GlobalVarType !55 #5
@has_invoked_pkg_init_literal = internal global i1 false, align 8, !GlobalVarType !55 #5
@Unit.Val = weak_odr hidden global %Unit.Type undef #5
@"$const_cjstring.2TIc0INYn5u" = private constant %"record.std.core:String" { ptr addrspace(1) null, i32 125, i32 32 } #6
@.cjstring.backing = private global ptr addrspace(1) null #5
@"$const_cjstring.fN0Mi1RbuMl" = private constant %"record.std.core:String" { ptr addrspace(1) null, i32 37, i32 88 } #6
@"$const_cjstring.c-J6RJj+YQj" = private constant %"record.std.core:String" { ptr addrspace(1) null, i32 230, i32 16 } #6
@"std.core:IndexOutOfBoundsException.ti" = external global %TypeInfo, !RelatedType !56 #1
@"std.core:ArrayIterator<Int64>.ti" = linkonce_odr hidden global %TypeInfo { ptr @"std.core:ArrayIterator<Int64>.name", i8 -128, i8 0, i16 3, i32 40, ptr null, i32 0, i8 8, i8 1, i16 -32765, ptr @"std.core:ArrayIterator<Int64>.ti.offsets", ptr @"std.core:ArrayIterator.tt", ptr @"std.core:ArrayIterator<Int64>.ti.typeArgs", ptr @"std.core:ArrayIterator<Int64>.ti.fields", ptr @"std.core:Iterator<Int64>.ti", ptr null, ptr null, ptr null }, !RelatedType !57 #1
@"RawArray<std.core:StackTraceElement>.ti" = linkonce_odr hidden global %TypeInfo { ptr @"RawArray<std.core:StackTraceElement>.name", i8 -126, i8 0, i16 0, i32 56, ptr null, i32 0, i8 1, i8 0, i16 -32768, ptr null, ptr @RawArray.tt, ptr null, ptr null, ptr @"std.core:StackTraceElement.ti", ptr null, ptr null, ptr null }, !RelatedType !58 #0
@"std.core:IllegalArgumentException.ti" = external global %TypeInfo, !RelatedType !59 #0
@"std.core:Array<UInt8>.ti" = linkonce_odr hidden global %TypeInfo { ptr @"std.core:Array<UInt8>.name", i8 22, i8 0, i16 3, i32 24, ptr null, i32 0, i8 8, i8 1, i16 -32768, ptr @"std.core:Array<UInt8>.ti.offsets", ptr @"std.core:Array.tt", ptr @"std.core:Array<UInt8>.ti.typeArgs", ptr @"std.core:Array<UInt8>.ti.fields", ptr null, ptr null, ptr null, ptr null }, !RelatedType !60 #0
@"$const_cjstring.ciQh56PO1Hn" = private constant %"record.std.core:String" { ptr addrspace(1) null, i32 3, i32 3 } #6
@"$const_cjstring.7wrqXNUnPzv" = private constant %"record.std.core:String" { ptr addrspace(1) null, i32 0, i32 3 } #6
@"RawArray<UInt8>.ti" = linkonce_odr hidden global %TypeInfo { ptr @"RawArray<UInt8>.name", i8 -126, i8 0, i16 0, i32 1, ptr null, i32 0, i8 1, i8 0, i16 -32768, ptr null, ptr @RawArray.tt, ptr null, ptr null, ptr @UInt8.ti, ptr null, ptr null, ptr null }, !RelatedType !61 #0
@"RawArray<Int64>.ti" = linkonce_odr hidden global %TypeInfo { ptr @"RawArray<Int64>.name", i8 -126, i8 0, i16 0, i32 8, ptr null, i32 0, i8 1, i8 0, i16 -32768, ptr null, ptr @RawArray.tt, ptr null, ptr null, ptr @Int64.ti, ptr null, ptr null, ptr null }, !RelatedType !62 #0
@"$const_cjstring.6L74QkhzLlH" = private constant %"record.std.core:String" { ptr addrspace(1) null, i32 157, i32 42 } #6
@"std.core:Exception.ti" = external global %TypeInfo, !RelatedType !63 #0
@"std.core:StringBuilder.ti" = external global %TypeInfo, !RelatedType !64 #1
@"$const_cjstring.2ZHBCuo3aLV" = private constant %"record.std.core:String" { ptr addrspace(1) null, i32 199, i32 31 } #6
@"$const_cjstring.2SRLaC8vdDF" = private constant %"record.std.core:String" { ptr addrspace(1) null, i32 281, i32 22 } #6
@"$const_cjstring.eQR+XJ4ePVG" = private constant %"record.std.core:String" { ptr addrspace(1) null, i32 279, i32 2 } #6
@"$const_cjstring.75WcuTD0aAC" = private constant %"record.std.core:String" { ptr addrspace(1) null, i32 246, i32 33 } #6
@"$const_cjstring.dC1+0h8dotQ" = private constant %"record.std.core:String" { ptr addrspace(1) null, i32 6, i32 31 } #6
@cj.sdk.version = private global [27 x i8] c"1.2.0-alpha.20260721165458\00", align 1
@.macro.reset.v2.failure = private unnamed_addr constant [61 x i8] c"reportResetFailureV1 status=-1; original details unavailable\00", align 1
@.macro.reset.v2.failure.1 = private unnamed_addr constant [61 x i8] c"reportResetFailureV1 status=-2; original details unavailable\00", align 1
@.macro.reset.v2.failure.2 = private unnamed_addr constant [61 x i8] c"reportResetFailureV1 status=-3; original details unavailable\00", align 1
@.macro.reset.v2.failure.3 = private unnamed_addr constant [61 x i8] c"reportResetFailureV1 status=-4; original details unavailable\00", align 1
@.macro.reset.v2.failure.4 = private unnamed_addr constant [61 x i8] c"reportResetFailureV1 status=-5; original details unavailable\00", align 1
@.macro.reset.v2.failure.5 = private unnamed_addr constant [99 x i8] c"reportResetFailureV1 returned a status outside its declared contract; original details unavailable\00", align 1
@.macro.reset.v2.failure.6 = private unnamed_addr constant [74 x i8] c"reportResetFailureV1 threw before returning; original details unavailable\00", align 1
@"$const_cjstring_data.aPDCXSLK5Sd" = private unnamed_addr constant [303 x i8] c"subaddRange out of bounds: range is 'Overshift: Value of right operand is greater than or equal to the width of left operand!Overshift: Negative shift count!Invalid argument 'step': must be non-zero.Index out of bounds: index is 'Divided by zero!Array slice step must be 1, got ''.', but array size is '"
@"RawArray<Int64>.name" = private unnamed_addr constant [16 x i8] c"RawArray<Int64>\00", align 1 #3
@RawArray.tt = external global %TypeTemplate
@"RawArray<UInt8>.name" = private unnamed_addr constant [16 x i8] c"RawArray<UInt8>\00", align 1 #3
@UInt8.ti = external global %TypeInfo, !RelatedType !65 #0
@"std.core:Array<UInt8>.name" = private unnamed_addr constant [22 x i8] c"std.core:Array<UInt8>\00", align 1 #3
@"std.core:Array<UInt8>.ti.fields" = private unnamed_addr constant [3 x ptr] [ptr @"RawArray<UInt8>.ti", ptr @Int64.ti, ptr @Int64.ti] #4
@"std.core:Array<UInt8>.ti.offsets" = private constant [3 x i32] [i32 0, i32 8, i32 16] #2
@"std.core:Array<UInt8>.ti.typeArgs" = private unnamed_addr constant [1 x ptr] [ptr @UInt8.ti] #7
@"std.core:Array.tt" = external global %TypeTemplate
@"RawArray<std.core:StackTraceElement>.name" = private unnamed_addr constant [37 x i8] c"RawArray<std.core:StackTraceElement>\00", align 1 #3
@"std.core:StackTraceElement.ti" = external global %TypeInfo, !RelatedType !66 #0
@"std.core:ArrayIterator<Int64>.name" = private unnamed_addr constant [30 x i8] c"std.core:ArrayIterator<Int64>\00", align 1 #3
@"std.core:Array<Int64>.ti" = linkonce_odr hidden global %TypeInfo { ptr @"std.core:Array<Int64>.name", i8 22, i8 0, i16 3, i32 24, ptr null, i32 0, i8 8, i8 1, i16 -32768, ptr @"std.core:Array<Int64>.ti.offsets", ptr @"std.core:Array.tt", ptr @"std.core:Array<Int64>.ti.typeArgs", ptr @"std.core:Array<Int64>.ti.fields", ptr null, ptr null, ptr null, ptr null }, !RelatedType !60 #0
@"std.core:ArrayIterator<Int64>.ti.fields" = private unnamed_addr constant [3 x ptr] [ptr @"std.core:Array<Int64>.ti", ptr @Int64.ti, ptr @Int64.ti] #4
@"std.core:ArrayIterator<Int64>.ti.offsets" = private constant [3 x i32] [i32 0, i32 24, i32 32] #2
@"std.core:ArrayIterator<Int64>.ti.typeArgs" = private unnamed_addr constant [1 x ptr] [ptr @Int64.ti] #7
@"std.core:Iterator<Int64>.ti" = linkonce_odr hidden global %TypeInfo { ptr @"std.core:Iterator<Int64>.name", i8 -128, i8 0, i16 0, i32 0, ptr null, i32 0, i8 1, i8 1, i16 -32766, ptr null, ptr @"std.core:Iterator.tt", ptr @"std.core:Iterator<Int64>.ti.typeArgs", ptr null, ptr @"std.core:Object.ti", ptr null, ptr null, ptr null }, !RelatedType !67 #1
@"std.core:ArrayIterator.tt" = external global %TypeTemplate
@"std.core:Iterator<Int64>.name" = private unnamed_addr constant [25 x i8] c"std.core:Iterator<Int64>\00", align 1 #3
@"std.core:Iterator<Int64>.ti.typeArgs" = private unnamed_addr constant [1 x ptr] [ptr @Int64.ti] #7
@"std.core:Object.ti" = external global %TypeInfo, !RelatedType !68 #0
@"std.core:Iterator.tt" = external global %TypeTemplate
@"std.core:Array<Int64>.name" = private unnamed_addr constant [22 x i8] c"std.core:Array<Int64>\00", align 1 #3
@"std.core:Array<Int64>.ti.fields" = private unnamed_addr constant [3 x ptr] [ptr @"RawArray<Int64>.ti", ptr @Int64.ti, ptr @Int64.ti] #4
@"std.core:Array<Int64>.ti.offsets" = private constant [3 x i32] [i32 0, i32 8, i32 16] #2
@"std.core:Array<Int64>.ti.typeArgs" = private unnamed_addr constant [1 x ptr] [ptr @Int64.ti] #7
@"tv:Token.name" = private unnamed_addr constant [9 x i8] c"tv:Token\00", align 1 #3
@"tv:Color.name" = private unnamed_addr constant [9 x i8] c"tv:Color\00", align 1 #3
@"tv:Color.ti.fields" = private unnamed_addr constant [1 x ptr] [ptr @Int32.ti] #4
@"tv:Color.ti.offsets" = private constant [1 x i32] zeroinitializer #2
@"tv:Tree.name" = private unnamed_addr constant [8 x i8] c"tv:Tree\00", align 1 #3
@"tv:Tree.ti.fields" = private unnamed_addr constant [2 x ptr] [ptr @Int32.ti, ptr @"tv:Leaf.ti"] #4
@"tv:Tree.ti.offsets" = private constant [2 x i32] [i32 0, i32 8] #2
@"tv:Leaf.name" = private unnamed_addr constant [8 x i8] c"tv:Leaf\00", align 1 #3
@Int8.ti = external global %TypeInfo, !RelatedType !69 #0
@"tv:Leaf.ti.fields" = private unnamed_addr constant [3 x ptr] [ptr @Int8.ti, ptr @Int64.ti, ptr @Int16.ti] #4
@"tv:Leaf.ti.offsets" = private constant [3 x i32] [i32 0, i32 8, i32 16] #2
@Unit.ti = external global %TypeInfo, !RelatedType !70 #0
@UInt32.ti = external global %TypeInfo, !RelatedType !71 #0
@UInt64.ti = external global %TypeInfo, !RelatedType !72 #0
@"Tuple<Int8,Int64,Int32>.ti" = linkonce_odr hidden global %TypeInfo { ptr @"Tuple<Int8,Int64,Int32>.name", i8 21, i8 0, i16 3, i32 24, ptr null, i32 0, i8 8, i8 3, i16 -32768, ptr @"Tuple<Int8,Int64,Int32>.ti.offsets", ptr @Tuple.tt, ptr @"Tuple<Int8,Int64,Int32>.ti.typeArgs", ptr @"Tuple<Int8,Int64,Int32>.ti.fields", ptr null, ptr null, ptr null, ptr null }, !RelatedType !73 #0
@Bool.ti = external global %TypeInfo, !RelatedType !74 #0
@"Tuple<Int64,Int64>.ti" = linkonce_odr hidden global %TypeInfo { ptr @"Tuple<Int64,Int64>.name", i8 21, i8 0, i16 2, i32 16, ptr null, i32 0, i8 8, i8 2, i16 -32768, ptr @"Tuple<Int64,Int64>.ti.offsets", ptr @Tuple.tt, ptr @"Tuple<Int64,Int64>.ti.typeArgs", ptr @"Tuple<Int64,Int64>.ti.fields", ptr null, ptr null, ptr null, ptr null }, !RelatedType !75 #0
@UInt16.ti = external global %TypeInfo, !RelatedType !76 #0
@"Tuple<Int8,Tuple<Int16,Int32>,Int64>.ti" = linkonce_odr hidden global %TypeInfo { ptr @"Tuple<Int8,Tuple<Int16,Int32>,Int64>.name", i8 21, i8 0, i16 3, i32 24, ptr null, i32 0, i8 8, i8 3, i16 -32768, ptr @"Tuple<Int8,Tuple<Int16,Int32>,Int64>.ti.offsets", ptr @Tuple.tt, ptr @"Tuple<Int8,Tuple<Int16,Int32>,Int64>.ti.typeArgs", ptr @"Tuple<Int8,Tuple<Int16,Int32>,Int64>.ti.fields", ptr null, ptr null, ptr null, ptr null }, !RelatedType !77 #0
@"std.core:Option<Int64>.ti" = linkonce_odr hidden global %TypeInfo { ptr @"std.core:Option<Int64>.name", i8 23, i8 0, i16 2, i32 16, ptr null, i32 0, i8 8, i8 1, i16 -32768, ptr @"std.core:Option<Int64>.ti.offsets", ptr @"std.core:Option.tt", ptr @"std.core:Option<Int64>.ti.typeArgs", ptr @"std.core:Option<Int64>.ti.fields", ptr null, ptr null, ptr null, ptr null }, !RelatedType !78 #0
@"std.core:Option<std.core:Object>.ti" = linkonce_odr hidden global %TypeInfo { ptr @"std.core:Option<std.core:Object>.name", i8 23, i8 0, i16 2, i32 8, ptr null, i32 0, i8 8, i8 1, i16 -32768, ptr @"std.core:Option<std.core:Object>.ti.offsets", ptr @"std.core:Option.tt", ptr @"std.core:Option<std.core:Object>.ti.typeArgs", ptr @"std.core:Option<std.core:Object>.ti.fields", ptr null, ptr null, ptr null, ptr null }, !RelatedType !79 #0
@"std.core:Option<Int32>.ti" = linkonce_odr hidden global %TypeInfo { ptr @"std.core:Option<Int32>.name", i8 23, i8 0, i16 2, i32 8, ptr null, i32 0, i8 4, i8 1, i16 -32768, ptr @"std.core:Option<Int32>.ti.offsets", ptr @"std.core:Option.tt", ptr @"std.core:Option<Int32>.ti.typeArgs", ptr @"std.core:Option<Int32>.ti.fields", ptr null, ptr null, ptr null, ptr null }, !RelatedType !80 #0
@"std.core:Option<Int32>.name" = private unnamed_addr constant [23 x i8] c"std.core:Option<Int32>\00", align 1 #3
@"std.core:Option<Int32>.ti.fields" = private unnamed_addr constant [2 x ptr] [ptr @Bool.ti, ptr @Int32.ti] #4
@"std.core:Option<Int32>.ti.offsets" = private constant [2 x i32] [i32 0, i32 4] #2
@"std.core:Option<Int32>.ti.typeArgs" = private unnamed_addr constant [1 x ptr] [ptr @Int32.ti] #7
@"std.core:Option<std.core:Object>.name" = private unnamed_addr constant [33 x i8] c"std.core:Option<std.core:Object>\00", align 1 #3
@"VArray<Int8,0>.ti" = linkonce_odr hidden global %TypeInfo { ptr @"VArray<Int8,0>.name", i8 20, i8 0, i16 0, i32 0, ptr null, i32 0, i8 1, i8 0, i16 -32768, ptr null, ptr @VArray.tt, ptr null, ptr null, ptr @Int8.ti, ptr null, ptr null, ptr null }, !RelatedType !81 #0
@"std.core:Option<std.core:Object>.ti.fields" = private unnamed_addr constant [2 x ptr] [ptr @"VArray<Int8,0>.ti", ptr @"std.core:Object.ti"] #4
@"std.core:Option<std.core:Object>.ti.offsets" = private constant [2 x i32] [i32 0, i32 8] #2
@"std.core:Option<std.core:Object>.ti.typeArgs" = private unnamed_addr constant [1 x ptr] [ptr @"std.core:Object.ti"] #7
@"VArray<Int8,0>.name" = private unnamed_addr constant [15 x i8] c"VArray<Int8,0>\00", align 1 #3
@VArray.tt = external global %TypeTemplate
@"std.core:Option<Int64>.name" = private unnamed_addr constant [23 x i8] c"std.core:Option<Int64>\00", align 1 #3
@"std.core:Option<Int64>.ti.fields" = private unnamed_addr constant [2 x ptr] [ptr @Bool.ti, ptr @Int64.ti] #4
@"std.core:Option<Int64>.ti.offsets" = private constant [2 x i32] [i32 0, i32 8] #2
@"std.core:Option<Int64>.ti.typeArgs" = private unnamed_addr constant [1 x ptr] [ptr @Int64.ti] #7
@"Tuple<Int8,Tuple<Int16,Int32>,Int64>.name" = private unnamed_addr constant [37 x i8] c"Tuple<Int8,Tuple<Int16,Int32>,Int64>\00", align 1 #3
@"Tuple<Int16,Int32>.ti" = linkonce_odr hidden global %TypeInfo { ptr @"Tuple<Int16,Int32>.name", i8 21, i8 0, i16 2, i32 8, ptr null, i32 0, i8 4, i8 2, i16 -32768, ptr @"Tuple<Int16,Int32>.ti.offsets", ptr @Tuple.tt, ptr @"Tuple<Int16,Int32>.ti.typeArgs", ptr @"Tuple<Int16,Int32>.ti.fields", ptr null, ptr null, ptr null, ptr null }, !RelatedType !82 #0
@"Tuple<Int8,Tuple<Int16,Int32>,Int64>.ti.fields" = private unnamed_addr constant [3 x ptr] [ptr @Int8.ti, ptr @"Tuple<Int16,Int32>.ti", ptr @Int64.ti] #4
@"Tuple<Int8,Tuple<Int16,Int32>,Int64>.ti.offsets" = private constant [3 x i32] [i32 0, i32 4, i32 16] #2
@"Tuple<Int8,Tuple<Int16,Int32>,Int64>.ti.typeArgs" = private unnamed_addr constant [3 x ptr] [ptr @Int8.ti, ptr @"Tuple<Int16,Int32>.ti", ptr @Int64.ti] #7
@Tuple.tt = external global %TypeTemplate
@"Tuple<Int16,Int32>.name" = private unnamed_addr constant [19 x i8] c"Tuple<Int16,Int32>\00", align 1 #3
@"Tuple<Int16,Int32>.ti.fields" = private unnamed_addr constant [2 x ptr] [ptr @Int16.ti, ptr @Int32.ti] #4
@"Tuple<Int16,Int32>.ti.offsets" = private constant [2 x i32] [i32 0, i32 4] #2
@"Tuple<Int16,Int32>.ti.typeArgs" = private unnamed_addr constant [2 x ptr] [ptr @Int16.ti, ptr @Int32.ti] #7
@"Tuple<Int64,Int64>.name" = private unnamed_addr constant [19 x i8] c"Tuple<Int64,Int64>\00", align 1 #3
@"Tuple<Int64,Int64>.ti.fields" = private unnamed_addr constant [2 x ptr] [ptr @Int64.ti, ptr @Int64.ti] #4
@"Tuple<Int64,Int64>.ti.offsets" = private constant [2 x i32] [i32 0, i32 8] #2
@"Tuple<Int64,Int64>.ti.typeArgs" = private unnamed_addr constant [2 x ptr] [ptr @Int64.ti, ptr @Int64.ti] #7
@"Tuple<Int8,Int64,Int32>.name" = private unnamed_addr constant [24 x i8] c"Tuple<Int8,Int64,Int32>\00", align 1 #3
@"Tuple<Int8,Int64,Int32>.ti.fields" = private unnamed_addr constant [3 x ptr] [ptr @Int8.ti, ptr @Int64.ti, ptr @Int32.ti] #4
@"Tuple<Int8,Int64,Int32>.ti.offsets" = private constant [3 x i32] [i32 0, i32 8, i32 16] #2
@"Tuple<Int8,Int64,Int32>.ti.typeArgs" = private unnamed_addr constant [3 x ptr] [ptr @Int8.ti, ptr @Int64.ti, ptr @Int32.ti] #7

; Function Attrs: minsize noinline optsize
define internal void @_CGP2tvfiHv() #8 gc "cangjie" personality ptr @"__cj_personality_v0$" !dbg !193 {
bb0:
  call void @_CGPatiiHv(), !dbg !197
  ret void, !dbg !197
}

define private i32 @"__cj_personality_v0$"(...) {
entry:
  ret i32 0
}

; Function Attrs: minsize optsize
declare void @_CGPatiiHv() #9 gc "cangjie"

; Function Attrs: minsize noinline optsize
define internal void @_CGP2tvflHv() #8 gc "cangjie" personality ptr @"__cj_personality_v0$" !dbg !198 {
bb0:
  call void @_CGPatilHv(), !dbg !199
  ret void, !dbg !199
}

; Function Attrs: minsize optsize
declare void @_CGPatilHv() #9 gc "cangjie"

; Function Attrs: minsize noinline optsize
define void @_CGP2tviiHv() #8 gc "cangjie" personality ptr @"__cj_personality_v0$" !dbg !200 {
bb0:
  call void @tv.cjstring.materialize.0(), !dbg !201
  %0 = load i1, ptr @"$has_applied_pkg_init_func", align 8, !dbg !202
  br i1 %0, label %bb1, label %bb2, !dbg !202

bb1:                                              ; preds = %bb0
  ret void, !dbg !202

bb2:                                              ; preds = %bb0
  call void @_CGP2tvilHv(), !dbg !201
  store i1 true, ptr @"$has_applied_pkg_init_func", align 8
  call void @_CGP2tvfiHv(), !dbg !202
  call void @llvm.cj.pre.initialize.package(ptr null), !dbg !202
  ret void, !dbg !202
}

; Function Attrs: nounwind
declare void @llvm.cj.pre.initialize.package(ptr) #10

; Function Attrs: minsize noinline optsize
define hidden void @tv.cjstring.materialize.0() #11 gc "cangjie" personality ptr @"__cj_personality_v0$" {
allocas:
  %cache.owner.token = alloca ptr, align 8
  br label %entry

entry:                                            ; preds = %allocas
  store ptr null, ptr %cache.owner.token, align 8
  %cache.begin = call i32 @CJ_MCC_PackageInitBegin(ptr @_CGP2tviiHv, ptr @tv.cjstring.materialize.0, i32 0, ptr %cache.owner.token)
  %0 = icmp eq i32 %cache.begin, 0
  br i1 %0, label %cache.execute, label %cache.check.ready

cache.execute:                                    ; preds = %entry
  %1 = load ptr, ptr %cache.owner.token, align 8
  %rawarray = invoke noalias ptr addrspace(1) @llvm.cj.malloc.array(ptr @"RawArray<UInt8>.ti", i64 303, i64 1)
          to label %normalDest unwind label %cache.unwind

normalDest:                                       ; preds = %cache.execute
  %2 = getelementptr inbounds ptr, ptr addrspace(1) %rawarray, i32 1
  %arr.idx.get.gep = getelementptr inbounds %ArrayLayout.UInt8, ptr addrspace(1) %2, i32 0, i32 1, i64 0
  call void @llvm.memcpy.p1.p0.i64(ptr addrspace(1) align 1 %arr.idx.get.gep, ptr align 1 @"$const_cjstring_data.aPDCXSLK5Sd", i64 303, i1 false)
  call void @llvm.cj.gcwrite.static.ref(ptr addrspace(1) %rawarray, ptr @.cjstring.backing)
  call void @CJ_MCC_PackageInitComplete(ptr %1)
  br label %cache.done

cache.check.ready:                                ; preds = %entry
  %3 = icmp eq i32 %cache.begin, 1
  br i1 %3, label %cache.done, label %cache.abort

cache.done:                                       ; preds = %cache.check.ready, %normalDest
  ret void

cache.unwind:                                     ; preds = %cache.execute
  %landingpad = landingpad token
          cleanup
  call void @CJ_MCC_PackageInitFail(ptr %1, i32 1)
  resume token %landingpad

cache.abort:                                      ; preds = %cache.check.ready
  call void @CJ_MCC_PackageInitAbort(ptr @_CGP2tviiHv, ptr @tv.cjstring.materialize.0, i32 0, i32 %cache.begin)
  unreachable
}

; Function Attrs: minsize noinline optsize
define void @_CGP2tvilHv() #8 gc "cangjie" personality ptr @"__cj_personality_v0$" !dbg !203 {
bb0:
  call void @tv.cjstring.materialize.0(), !dbg !204
  %0 = load i1, ptr @has_invoked_pkg_init_literal, align 8, !dbg !205
  br i1 %0, label %bb1, label %bb2, !dbg !205

bb1:                                              ; preds = %bb0
  ret void, !dbg !205

bb2:                                              ; preds = %bb0
  store i1 true, ptr @has_invoked_pkg_init_literal, align 8
  call void @_CGP2tvflHv(), !dbg !205
  ret void, !dbg !205
}

define noundef i32 @_CN2tv10toUnsignedHa(i8 noundef %x) #12 gc "cangjie" personality ptr @"__cj_personality_v0$" !dbg !206 !ReflectionFunc !94 {
allocas:
  br label %bb0

bb0:                                              ; preds = %allocas
  %sextortrunc = sext i8 %x to i32, !dbg !208
  ret i32 %sextortrunc, !dbg !208
}

define noundef i64 @_CN2tv11reinterpretHm(i64 noundef %x) #12 gc "cangjie" personality ptr @"__cj_personality_v0$" !dbg !209 !ReflectionFunc !97 {
allocas:
  br label %bb0

bb0:                                              ; preds = %allocas
  ret i64 %x, !dbg !210
}

define noundef i32 @_CN2tv3tagHRNY_4TreeE(ptr noalias readonly captures(none) %x) #12 gc "cangjie" personality ptr @"__cj_personality_v0$" !dbg !211 !ReflectionFunc !100 !cj.param.layouts !212 {
allocas:
  br label %bb0

bb0:                                              ; preds = %allocas
  %field = getelementptr inbounds nuw %"record.tv:Tree", ptr %x, i32 0, i32 0, !dbg !213
  %0 = load i32, ptr %field, align 1, !dbg !213
  ret i32 %0, !dbg !213
}

define noundef i32 @_CN2tv3tupHT2_aliE(ptr noalias %x) #12 gc "cangjie" personality ptr @"__cj_personality_v0$" !dbg !214 !ReflectionFunc !103 !cj.param.layouts !215 {
allocas:
  br label %bb0

bb0:                                              ; preds = %allocas
  %field = getelementptr inbounds nuw %"Tuple<Int8,Int64,Int32>", ptr %x, i32 0, i32 2, !dbg !216
  %0 = load i32, ptr %field, align 1, !dbg !216
  ret i32 %0, !dbg !216
}

define void @"_CN2tv4Leaf6<init>Hals"(ptr addrspace(1) noalias %this, ptr addrspace(1) %"$BP", i8 noundef %a, i64 noundef %b, i16 noundef %c, ptr %outerTI) #13 gc "cangjie" personality ptr @"__cj_personality_v0$" !dbg !217 {
bb0:
  %store.elem.addr = getelementptr inbounds nuw %"record.tv:Leaf", ptr addrspace(1) %this, i32 0, i32 0, !dbg !218
  store i8 %a, ptr addrspace(1) %store.elem.addr, align 1, !dbg !218
  %store.elem.addr1 = getelementptr inbounds nuw %"record.tv:Leaf", ptr addrspace(1) %this, i32 0, i32 1, !dbg !219
  store i64 %b, ptr addrspace(1) %store.elem.addr1, align 1, !dbg !219
  %store.elem.addr2 = getelementptr inbounds nuw %"record.tv:Leaf", ptr addrspace(1) %this, i32 0, i32 2, !dbg !220
  store i16 %c, ptr addrspace(1) %store.elem.addr2, align 1, !dbg !220
  ret void, !dbg !221
}

define void @"_CN2tv4Tree6<init>HiRNY_4LeafE"(ptr addrspace(1) noalias %this, ptr addrspace(1) %"$BP", i32 noundef %tag, ptr noalias readonly captures(none) %leaf, ptr %outerTI) #13 gc "cangjie" personality ptr @"__cj_personality_v0$" !dbg !222 !cj.param.layouts !223 {
bb0:
  %store.elem.addr = getelementptr inbounds nuw %"record.tv:Tree", ptr addrspace(1) %this, i32 0, i32 0, !dbg !224
  store i32 %tag, ptr addrspace(1) %store.elem.addr, align 1, !dbg !224
  %store.elem.addr1 = getelementptr inbounds nuw %"record.tv:Tree", ptr addrspace(1) %this, i32 0, i32 1, !dbg !225
  %typed.copy.src.field = getelementptr inbounds nuw %"record.tv:Leaf", ptr %leaf, i32 0, i32 0, !dbg !225
  %typed.copy.dst.field = getelementptr inbounds nuw %"record.tv:Leaf", ptr addrspace(1) %store.elem.addr1, i32 0, i32 0, !dbg !225
  %typed.copy.leaf = load i8, ptr %typed.copy.src.field, align 1, !dbg !225
  store i8 %typed.copy.leaf, ptr addrspace(1) %typed.copy.dst.field, align 1, !dbg !225
  %typed.copy.src.field2 = getelementptr inbounds nuw %"record.tv:Leaf", ptr %leaf, i32 0, i32 1, !dbg !225
  %typed.copy.dst.field3 = getelementptr inbounds nuw %"record.tv:Leaf", ptr addrspace(1) %store.elem.addr1, i32 0, i32 1, !dbg !225
  %typed.copy.leaf4 = load i64, ptr %typed.copy.src.field2, align 1, !dbg !225
  store i64 %typed.copy.leaf4, ptr addrspace(1) %typed.copy.dst.field3, align 1, !dbg !225
  %typed.copy.src.field5 = getelementptr inbounds nuw %"record.tv:Leaf", ptr %leaf, i32 0, i32 2, !dbg !225
  %typed.copy.dst.field6 = getelementptr inbounds nuw %"record.tv:Leaf", ptr addrspace(1) %store.elem.addr1, i32 0, i32 2, !dbg !225
  %typed.copy.leaf7 = load i16, ptr %typed.copy.src.field5, align 1, !dbg !225
  store i16 %typed.copy.leaf7, ptr addrspace(1) %typed.copy.dst.field6, align 1, !dbg !225
  ret void, !dbg !226
}

define noundef i16 @_CN2tv4deepHRNY_4TreeE(ptr noalias readonly captures(none) %x) #12 gc "cangjie" personality ptr @"__cj_personality_v0$" !dbg !227 !ReflectionFunc !106 !cj.param.layouts !212 {
allocas:
  br label %bb0

bb0:                                              ; preds = %allocas
  %field = getelementptr inbounds nuw %"record.tv:Tree", ptr %x, i32 0, i32 1, !dbg !228
  %field1 = getelementptr inbounds nuw %"record.tv:Leaf", ptr %field, i32 0, i32 2, !dbg !228
  %0 = load i16, ptr %field1, align 1, !dbg !228
  ret i16 %0, !dbg !228
}

define noundef i16 @_CN2tv4lastHRNY_4LeafE(ptr noalias readonly captures(none) %x) #12 gc "cangjie" personality ptr @"__cj_personality_v0$" !dbg !229 !ReflectionFunc !107 !cj.param.layouts !230 {
allocas:
  br label %bb0

bb0:                                              ; preds = %allocas
  %field = getelementptr inbounds nuw %"record.tv:Leaf", ptr %x, i32 0, i32 2, !dbg !231
  %0 = load i16, ptr %field, align 1, !dbg !231
  ret i16 %0, !dbg !231
}

; Function Attrs: inlinehint
define noundef i64 @_CN2tv4leftHll(i64 noundef %x, i64 noundef %y) #14 gc "cangjie" personality ptr @"__cj_personality_v0$" !dbg !232 !ReflectionFunc !110 {
allocas:
  br label %bb0

bb0:                                              ; preds = %allocas
  %shift.range.check = icmp uge i64 %y, 64, !dbg !233
  br i1 %shift.range.check, label %shift.overshift, label %shift.ok, !dbg !233, !prof !234

shift.overshift:                                  ; preds = %bb0
  %shift.negative.check = icmp slt i64 %y, 0, !dbg !233
  br i1 %shift.negative.check, label %shift.negative, label %shift.too.large, !dbg !233

shift.negative:                                   ; preds = %shift.overshift
  call void @"rt$CreateArithmeticException_msg.cold.$const_cjstring.2TIc0INYn5u"(), !dbg !233
  unreachable, !dbg !233

shift.too.large:                                  ; preds = %shift.overshift
  call void @"rt$CreateArithmeticException_msg.cold.$const_cjstring.fN0Mi1RbuMl"(), !dbg !233
  unreachable, !dbg !233

shift.ok:                                         ; preds = %bb0
  %shl = shl i64 %x, %y, !dbg !233
  ret i64 %shl, !dbg !233
}

; Function Attrs: cold minsize noinline noreturn optsize
define internal void @"rt$CreateArithmeticException_msg.cold.$const_cjstring.2TIc0INYn5u"() #15 gc "cangjie" personality ptr @"__cj_personality_v0$" {
allocas:
  %string.literal = alloca %"record.std.core:String", align 8
  call void @llvm.cj.memset.p0(ptr align 8 %string.literal, i8 0, i64 16, i1 false)
  br label %entry

entry:                                            ; preds = %allocas
  %0 = call ptr addrspace(1) @llvm.cj.gcread.static.ref(ptr @.cjstring.backing)
  %1 = getelementptr inbounds nuw %"record.std.core:String", ptr %string.literal, i32 0, i32 0
  store ptr addrspace(1) %0, ptr %1, align 8
  %2 = load i32, ptr getelementptr inbounds nuw (%"record.std.core:String", ptr @"$const_cjstring.2TIc0INYn5u", i32 0, i32 1), align 1
  %3 = getelementptr inbounds nuw %"record.std.core:String", ptr %string.literal, i32 0, i32 1
  store i32 %2, ptr %3, align 8
  %4 = getelementptr inbounds nuw %"record.std.core:String", ptr %string.literal, i32 0, i32 2
  store i32 32, ptr %4, align 4
  %exception = call ptr addrspace(1) @"rt$CreateArithmeticException_msg"(ptr %string.literal)
  call void @llvm.cj.throw.exception(ptr addrspace(1) %exception) #35
  unreachable
}

; Function Attrs: nounwind willreturn memory(argmem: read)
declare ptr addrspace(1) @llvm.cj.gcread.static.ref(ptr captures(none)) #16

; Function Attrs: noinline
declare !cj.param.layouts !235 align 8 ptr addrspace(1) @"rt$CreateArithmeticException_msg"(ptr readonly captures(none)) #17 gc "cangjie"

declare void @llvm.cj.throw.exception(ptr addrspace(1))

; Function Attrs: nounwind willreturn memory(argmem: write)
declare void @llvm.cj.memset.p0(ptr writeonly captures(none), i8, i64, i1) #18

; Function Attrs: cold minsize noinline noreturn optsize
define internal void @"rt$CreateArithmeticException_msg.cold.$const_cjstring.fN0Mi1RbuMl"() #15 gc "cangjie" personality ptr @"__cj_personality_v0$" {
allocas:
  %string.literal = alloca %"record.std.core:String", align 8
  call void @llvm.cj.memset.p0(ptr align 8 %string.literal, i8 0, i64 16, i1 false)
  br label %entry

entry:                                            ; preds = %allocas
  %0 = call ptr addrspace(1) @llvm.cj.gcread.static.ref(ptr @.cjstring.backing)
  %1 = getelementptr inbounds nuw %"record.std.core:String", ptr %string.literal, i32 0, i32 0
  store ptr addrspace(1) %0, ptr %1, align 8
  %2 = load i32, ptr getelementptr inbounds nuw (%"record.std.core:String", ptr @"$const_cjstring.fN0Mi1RbuMl", i32 0, i32 1), align 1
  %3 = getelementptr inbounds nuw %"record.std.core:String", ptr %string.literal, i32 0, i32 1
  store i32 %2, ptr %3, align 8
  %4 = getelementptr inbounds nuw %"record.std.core:String", ptr %string.literal, i32 0, i32 2
  store i32 88, ptr %4, align 4
  %exception = call ptr addrspace(1) @"rt$CreateArithmeticException_msg"(ptr %string.literal)
  call void @llvm.cj.throw.exception(ptr addrspace(1) %exception) #35
  unreachable
}

define noundef i1 @_CN2tv4lessHii(i32 noundef %x, i32 noundef %y) #12 gc "cangjie" personality ptr @"__cj_personality_v0$" !dbg !236 !ReflectionFunc !114 {
allocas:
  br label %bb0

bb0:                                              ; preds = %allocas
  %LT = icmp slt i32 %x, %y, !dbg !237
  ret i1 %LT, !dbg !237
}

define noundef i32 @_CN2tv4manyHl(i64 noundef %x) #12 gc "cangjie" personality ptr @"__cj_personality_v0$" !dbg !238 !ReflectionFunc !118 {
allocas:
  br label %bb0

bb0:                                              ; preds = %allocas
  switch i64 %x, label %bb6 [
    i64 0, label %bb3
    i64 1, label %bb4
    i64 2, label %bb5
  ], !dbg !239

bb6:                                              ; preds = %bb0
  br label %bb2, !dbg !240

bb2:                                              ; preds = %bb5, %bb4, %bb3, %bb6
  %alloca1.0 = phi i32 [ 42, %bb6 ], [ 90, %bb3 ], [ 87, %bb4 ], [ 13, %bb5 ], !dbg !242
  ret i32 %alloca1.0, !dbg !239

bb3:                                              ; preds = %bb0
  br label %bb2, !dbg !243

bb4:                                              ; preds = %bb0
  br label %bb2, !dbg !245

bb5:                                              ; preds = %bb0
  br label %bb2, !dbg !247
}

define noundef i64 @_CN2tv4pairHT1_llE(ptr noalias %x) #12 gc "cangjie" personality ptr @"__cj_personality_v0$" !dbg !249 !ReflectionFunc !120 !cj.param.layouts !250 {
allocas:
  br label %bb0

bb0:                                              ; preds = %allocas
  %field = getelementptr inbounds nuw %"Tuple<Int64,Int64>", ptr %x, i32 0, i32 0, !dbg !251
  %0 = load i64, ptr %field, align 1, !dbg !251
  %field1 = getelementptr inbounds nuw %"Tuple<Int64,Int64>", ptr %x, i32 0, i32 1, !dbg !252
  %1 = load i64, ptr %field1, align 1, !dbg !252
  %Sub = sub i64 %0, %1, !dbg !251
  ret i64 %Sub, !dbg !251
}

define noundef i64 @_CN2tv4pickHmmm(i64 noundef %x, i64 noundef %y, i64 noundef %z) #12 gc "cangjie" personality ptr @"__cj_personality_v0$" !dbg !253 !ReflectionFunc !123 {
allocas:
  br label %bb0

bb0:                                              ; preds = %allocas
  %GE = icmp uge i64 %x, %y, !dbg !254
  br i1 %GE, label %bb3, label %bb7, !dbg !255

bb3:                                              ; preds = %bb0
  %GE3 = icmp uge i64 %x, %z, !dbg !256
  br i1 %GE3, label %bb5, label %bb6, !dbg !257

bb5:                                              ; preds = %bb3
  br label %bb4, !dbg !258

bb4:                                              ; preds = %bb6, %bb5
  %alloca2.0 = phi i64 [ %x, %bb5 ], [ %z, %bb6 ], !dbg !257
  br label %bb2, !dbg !258

bb2:                                              ; preds = %bb8, %bb4
  %alloca1.0 = phi i64 [ %alloca2.0, %bb4 ], [ %alloca4.0, %bb8 ], !dbg !255
  ret i64 %alloca1.0, !dbg !255

bb6:                                              ; preds = %bb3
  br label %bb4, !dbg !258

bb7:                                              ; preds = %bb0
  %GT = icmp ugt i64 %y, %z, !dbg !259
  br i1 %GT, label %bb9, label %bb10, !dbg !260

bb9:                                              ; preds = %bb7
  br label %bb8, !dbg !258

bb8:                                              ; preds = %bb10, %bb9
  %alloca4.0 = phi i64 [ %y, %bb9 ], [ %z, %bb10 ], !dbg !260
  br label %bb2, !dbg !258

bb10:                                             ; preds = %bb7
  br label %bb8, !dbg !258
}

define noundef i64 @_CN2tv4wideHa(i8 noundef %x) #12 gc "cangjie" personality ptr @"__cj_personality_v0$" !dbg !261 !ReflectionFunc !127 {
allocas:
  br label %bb0

bb0:                                              ; preds = %allocas
  %sextortrunc = sext i8 %x to i64, !dbg !262
  ret i64 %sextortrunc, !dbg !262
}

define noundef i1 @_CN2tv5aboveHaa(i8 noundef %x, i8 noundef %y) #12 gc "cangjie" personality ptr @"__cj_personality_v0$" !dbg !263 !ReflectionFunc !128 {
allocas:
  br label %bb0

bb0:                                              ; preds = %allocas
  %GT = icmp sgt i8 %x, %y, !dbg !264
  ret i1 %GT, !dbg !264
}

define noundef i16 @_CN2tv5clampHs(i16 noundef %x) #12 gc "cangjie" personality ptr @"__cj_personality_v0$" !dbg !265 !ReflectionFunc !131 {
allocas:
  br label %bb0

bb0:                                              ; preds = %allocas
  %LT = icmp slt i16 %x, -5, !dbg !266
  br i1 %LT, label %bb3, label %bb4, !dbg !267

bb3:                                              ; preds = %bb0
  br label %bb2, !dbg !268

bb2:                                              ; preds = %bb5, %bb3
  %alloca1.0 = phi i16 [ -5, %bb3 ], [ %alloca2.0, %bb5 ], !dbg !267
  ret i16 %alloca1.0, !dbg !267

bb4:                                              ; preds = %bb0
  %GT = icmp sgt i16 %x, 12, !dbg !269
  br i1 %GT, label %bb6, label %bb7, !dbg !270

bb6:                                              ; preds = %bb4
  br label %bb5, !dbg !268

bb5:                                              ; preds = %bb7, %bb6
  %alloca2.0 = phi i16 [ 12, %bb6 ], [ %x, %bb7 ], !dbg !270
  br label %bb2, !dbg !268

bb7:                                              ; preds = %bb4
  br label %bb5, !dbg !268
}

define noundef i32 @_CN2tv5colorHNNY_5ColorE(i32 noundef %x) #12 gc "cangjie" personality ptr @"__cj_personality_v0$" !dbg !271 !ReflectionFunc !134 {
allocas:
  br label %bb0

bb0:                                              ; preds = %allocas
  switch i32 %x, label %bb7 [
    i32 0, label %bb3
    i32 1, label %bb4
    i32 2, label %bb5
    i32 3, label %bb6
  ], !dbg !272

bb7:                                              ; preds = %bb0
  ret i32 undef, !dbg !273

bb3:                                              ; preds = %bb0
  br label %bb2, !dbg !274

bb2:                                              ; preds = %bb6, %bb5, %bb4, %bb3
  %alloca1.0 = phi i32 [ 12, %bb3 ], [ 13, %bb4 ], [ 14, %bb5 ], [ 11, %bb6 ], !dbg !276
  ret i32 %alloca1.0, !dbg !272

bb4:                                              ; preds = %bb0
  br label %bb2, !dbg !277

bb5:                                              ; preds = %bb0
  br label %bb2, !dbg !279

bb6:                                              ; preds = %bb0
  br label %bb2, !dbg !281
}

define noundef i32 @_CN2tv5comboHii(i32 noundef %x, i32 noundef %y) #12 gc "cangjie" personality ptr @"__cj_personality_v0$" !dbg !283 !ReflectionFunc !137 {
allocas:
  br label %bb0

bb0:                                              ; preds = %allocas
  %and = and i32 %x, %y, !dbg !284
  %or = or i32 %x, %y, !dbg !285
  %xor = xor i32 %and, %or, !dbg !286
  ret i32 %xor, !dbg !286
}

define noundef i64 @_CN2tv5fieldHRNY_4LeafE(ptr noalias readonly captures(none) %x) #12 gc "cangjie" personality ptr @"__cj_personality_v0$" !dbg !287 !ReflectionFunc !138 !cj.param.layouts !230 {
allocas:
  br label %bb0

bb0:                                              ; preds = %allocas
  %field = getelementptr inbounds nuw %"record.tv:Leaf", ptr %x, i32 0, i32 1, !dbg !288
  %0 = load i64, ptr %field, align 1, !dbg !288
  ret i64 %0, !dbg !288
}

define noundef i8 @_CN2tv5firstHRNY_4LeafE(ptr noalias readonly captures(none) %x) #12 gc "cangjie" personality ptr @"__cj_personality_v0$" !dbg !289 !ReflectionFunc !139 !cj.param.layouts !230 {
allocas:
  br label %bb0

bb0:                                              ; preds = %allocas
  %field = getelementptr inbounds nuw %"record.tv:Leaf", ptr %x, i32 0, i32 0, !dbg !290
  %0 = load i8, ptr %field, align 1, !dbg !290
  ret i8 %0, !dbg !290
}

; Function Attrs: inlinehint
define noundef i32 @_CN2tv5leftUHjh(i32 noundef %x, i8 noundef %y) #14 gc "cangjie" personality ptr @"__cj_personality_v0$" !dbg !291 !ReflectionFunc !140 {
allocas:
  br label %bb0

bb0:                                              ; preds = %allocas
  %shift.range.check = icmp uge i8 %y, 32, !dbg !292
  br i1 %shift.range.check, label %shift.overshift, label %shift.ok, !dbg !292, !prof !234

shift.overshift:                                  ; preds = %bb0
  %shift.negative.check = icmp slt i8 %y, 0, !dbg !292
  br i1 %shift.negative.check, label %shift.negative, label %shift.too.large, !dbg !292

shift.negative:                                   ; preds = %shift.overshift
  call void @"rt$CreateArithmeticException_msg.cold.$const_cjstring.2TIc0INYn5u"(), !dbg !292
  unreachable, !dbg !292

shift.too.large:                                  ; preds = %shift.overshift
  call void @"rt$CreateArithmeticException_msg.cold.$const_cjstring.fN0Mi1RbuMl"(), !dbg !292
  unreachable, !dbg !292

shift.ok:                                         ; preds = %bb0
  %zext = zext i8 %y to i32, !dbg !292
  %shl = shl i32 %x, %zext, !dbg !292
  ret i32 %shl, !dbg !292
}

define noundef i1 @_CN2tv5lessUHjj(i32 noundef %x, i32 noundef %y) #12 gc "cangjie" personality ptr @"__cj_personality_v0$" !dbg !293 !ReflectionFunc !144 {
allocas:
  br label %bb0

bb0:                                              ; preds = %allocas
  %LT = icmp ult i32 %x, %y, !dbg !294
  ret i1 %LT, !dbg !294
}

; Function Attrs: inlinehint
define noundef i32 @_CN2tv5rightHia(i32 noundef %x, i8 noundef %y) #14 gc "cangjie" personality ptr @"__cj_personality_v0$" !dbg !295 !ReflectionFunc !147 {
allocas:
  br label %bb0

bb0:                                              ; preds = %allocas
  %shift.range.check = icmp uge i8 %y, 32, !dbg !296
  br i1 %shift.range.check, label %shift.overshift, label %shift.ok, !dbg !296, !prof !234

shift.overshift:                                  ; preds = %bb0
  %shift.negative.check = icmp slt i8 %y, 0, !dbg !296
  br i1 %shift.negative.check, label %shift.negative, label %shift.too.large, !dbg !296

shift.negative:                                   ; preds = %shift.overshift
  call void @"rt$CreateArithmeticException_msg.cold.$const_cjstring.2TIc0INYn5u"(), !dbg !296
  unreachable, !dbg !296

shift.too.large:                                  ; preds = %shift.overshift
  call void @"rt$CreateArithmeticException_msg.cold.$const_cjstring.fN0Mi1RbuMl"(), !dbg !296
  unreachable, !dbg !296

shift.ok:                                         ; preds = %bb0
  %sext = sext i8 %y to i32, !dbg !296
  %ashr = ashr i32 %x, %sext, !dbg !296
  ret i32 %ashr, !dbg !296
}

define noundef i64 @_CN2tv5tokenHNNY_5TokenE(ptr noalias %x) #12 gc "cangjie" personality ptr @"__cj_personality_v0$" !dbg !297 !ReflectionFunc !149 {
allocas:
  br label %bb0

bb0:                                              ; preds = %allocas
  %0 = load i32, ptr %x, align 1, !dbg !298, !range !299
  %Equal = icmp eq i32 %0, 0, !dbg !300
  br i1 %Equal, label %bb4, label %bb3, !dbg !302

bb4:                                              ; preds = %bb0
  br label %bb2, !dbg !303

bb2:                                              ; preds = %bb14, %bb7, %bb9, %bb4
  %alloca1.0 = phi i64 [ 99, %bb4 ], [ %2, %bb9 ], [ %sextortrunc, %bb14 ], [ undef, %bb7 ]
  ret i64 %alloca1.0, !dbg !305

bb3:                                              ; preds = %bb0
  %1 = load i32, ptr %x, align 1, !dbg !298, !range !299
  %Equal2 = icmp eq i32 %1, 1, !dbg !300
  br i1 %Equal2, label %bb9, label %bb7, !dbg !302

bb9:                                              ; preds = %bb3
  %enum.field.ptr = getelementptr inbounds i8, ptr %x, i32 4, !dbg !298
  %2 = load i64, ptr %enum.field.ptr, align 1, !dbg !298
  br label %bb2, !dbg !306

bb7:                                              ; preds = %bb3
  %3 = load i32, ptr %x, align 1, !dbg !306, !range !299
  %Equal3 = icmp eq i32 %3, 2, !dbg !300
  br i1 %Equal3, label %bb14, label %bb2, !dbg !302

bb14:                                             ; preds = %bb7
  %enum.field.ptr4 = getelementptr inbounds i8, ptr %x, i32 4, !dbg !298
  %4 = load i16, ptr %enum.field.ptr4, align 1, !dbg !298
  %sextortrunc = sext i16 %4 to i64, !dbg !308
  br label %bb2, !dbg !310
}

define noundef i32 @_CN2tv6affineHjj(i32 noundef %x, i32 noundef %y) #12 gc "cangjie" personality ptr @"__cj_personality_v0$" !dbg !311 !ReflectionFunc !152 {
allocas:
  br label %bb0

bb0:                                              ; preds = %allocas
  %Mul = mul i32 %x, 17, !dbg !312
  %Add = add i32 %Mul, %y, !dbg !312
  %Sub = sub i32 %Add, 5, !dbg !312
  ret i32 %Sub, !dbg !312
}

define noundef i1 @_CN2tv6atMostHll(i64 noundef %x, i64 noundef %y) #12 gc "cangjie" personality ptr @"__cj_personality_v0$" !dbg !313 !ReflectionFunc !153 {
allocas:
  br label %bb0

bb0:                                              ; preds = %allocas
  %LE = icmp sle i64 %x, %y, !dbg !314
  ret i1 %LE, !dbg !314
}

define noundef i32 @_CN2tv6chooseHii(i32 noundef %x, i32 noundef %y) #12 gc "cangjie" personality ptr @"__cj_personality_v0$" !dbg !315 !ReflectionFunc !154 {
allocas:
  br label %bb0

bb0:                                              ; preds = %allocas
  %LT = icmp slt i32 %x, %y, !dbg !316
  br i1 %LT, label %bb3, label %bb4, !dbg !317

bb3:                                              ; preds = %bb0
  %Add = add i32 %x, %y, !dbg !318
  br label %bb2, !dbg !319

bb2:                                              ; preds = %bb4, %bb3
  %alloca1.0 = phi i32 [ %Add, %bb3 ], [ %Sub, %bb4 ], !dbg !317
  ret i32 %alloca1.0, !dbg !317

bb4:                                              ; preds = %bb0
  %Sub = sub i32 %x, %y, !dbg !320
  br label %bb2, !dbg !319
}

define noundef i64 @_CN2tv6deeperHRNY_4TreeE(ptr noalias readonly captures(none) %x) #12 gc "cangjie" personality ptr @"__cj_personality_v0$" !dbg !321 !ReflectionFunc !155 !cj.param.layouts !212 {
allocas:
  br label %bb0

bb0:                                              ; preds = %allocas
  %field = getelementptr inbounds nuw %"record.tv:Tree", ptr %x, i32 0, i32 1, !dbg !322
  %field1 = getelementptr inbounds nuw %"record.tv:Leaf", ptr %field, i32 0, i32 1, !dbg !322
  %0 = load i64, ptr %field1, align 1, !dbg !322
  ret i64 %0, !dbg !322
}

define noundef i1 @_CN2tv6equalUHtt(i16 noundef %x, i16 noundef %y) #12 gc "cangjie" personality ptr @"__cj_personality_v0$" !dbg !323 !ReflectionFunc !156 {
allocas:
  br label %bb0

bb0:                                              ; preds = %allocas
  %Equal = icmp eq i16 %x, %y, !dbg !324
  ret i1 %Equal, !dbg !324
}

define noundef i8 @_CN2tv6narrowHl(i64 noundef %x) #12 gc "cangjie" personality ptr @"__cj_personality_v0$" !dbg !325 !ReflectionFunc !160 {
allocas:
  br label %bb0

bb0:                                              ; preds = %allocas
  %sextortrunc = trunc i64 %x to i8, !dbg !326
  ret i8 %sextortrunc, !dbg !326
}

define noundef i32 @_CN2tv6nestedHT2_aT1_siElE(ptr noalias %x) #12 gc "cangjie" personality ptr @"__cj_personality_v0$" !dbg !327 !ReflectionFunc !161 !cj.param.layouts !328 {
allocas:
  br label %bb0

bb0:                                              ; preds = %allocas
  %field = getelementptr inbounds nuw %"Tuple<Int8,Tuple<Int16,Int32>,Int64>", ptr %x, i32 0, i32 1, !dbg !329
  %field1 = getelementptr inbounds nuw %"Tuple<Int16,Int32>", ptr %field, i32 0, i32 1, !dbg !329
  %0 = load i32, ptr %field1, align 1, !dbg !329
  ret i32 %0, !dbg !329
}

define noundef i64 @_CN2tv6optIntHNNat6OptionIlE(ptr noalias %x) #12 gc "cangjie" personality ptr @"__cj_personality_v0$" !dbg !330 !ReflectionFunc !164 !cj.param.layouts !331 {
allocas:
  br label %bb0

bb0:                                              ; preds = %allocas
  %0 = getelementptr inbounds nuw %"enum.std.core:Option<Int64>", ptr %x, i32 0, i32 0, !dbg !332
  %1 = load i1, ptr %0, align 1, !dbg !332
  %Equal = icmp eq i1 %1, false, !dbg !333
  br i1 %Equal, label %bb5, label %bb3, !dbg !335

bb5:                                              ; preds = %bb0
  %2 = getelementptr inbounds nuw %"enum.std.core:Option<Int64>", ptr %x, i32 0, i32 1, !dbg !332
  %3 = load i64, ptr %2, align 1, !dbg !332
  br label %bb2, !dbg !336

bb2:                                              ; preds = %bb9, %bb3, %bb5
  %alloca1.0 = phi i64 [ %3, %bb5 ], [ -7, %bb9 ], [ undef, %bb3 ]
  ret i64 %alloca1.0, !dbg !338

bb3:                                              ; preds = %bb0
  %4 = getelementptr inbounds nuw %"enum.std.core:Option<Int64>", ptr %x, i32 0, i32 0, !dbg !332
  %5 = load i1, ptr %4, align 1, !dbg !332
  %Equal2 = icmp eq i1 %5, true, !dbg !333
  br i1 %Equal2, label %bb9, label %bb2, !dbg !335

bb9:                                              ; preds = %bb3
  br label %bb2, !dbg !339
}

define noundef i32 @_CN2tv6optRefHNNat6OptionICNat6ObjectEE(ptr addrspace(1) %x) #12 gc "cangjie" personality ptr @"__cj_personality_v0$" !dbg !341 !ReflectionFunc !167 {
allocas:
  br label %bb0

bb0:                                              ; preds = %allocas
  %0 = icmp eq ptr addrspace(1) %x, null, !dbg !342
  %Equal = icmp eq i1 %0, false, !dbg !343
  br i1 %Equal, label %bb5, label %bb3, !dbg !345

bb5:                                              ; preds = %bb0
  br label %bb2, !dbg !346

bb2:                                              ; preds = %bb9, %bb3, %bb5
  %alloca1.0 = phi i32 [ 33, %bb5 ], [ -7, %bb9 ], [ undef, %bb3 ]
  ret i32 %alloca1.0, !dbg !348

bb3:                                              ; preds = %bb0
  %1 = icmp eq ptr addrspace(1) %x, null, !dbg !342
  %Equal2 = icmp eq i1 %1, true, !dbg !343
  br i1 %Equal2, label %bb9, label %bb2, !dbg !345

bb9:                                              ; preds = %bb3
  br label %bb2, !dbg !349
}

; Function Attrs: inlinehint
define noundef i16 @_CN2tv6rightUHtl(i16 noundef %x, i64 noundef %y) #14 gc "cangjie" personality ptr @"__cj_personality_v0$" !dbg !351 !ReflectionFunc !170 {
allocas:
  br label %bb0

bb0:                                              ; preds = %allocas
  %shift.range.check = icmp uge i64 %y, 16, !dbg !352
  br i1 %shift.range.check, label %shift.overshift, label %shift.ok, !dbg !352, !prof !234

shift.overshift:                                  ; preds = %bb0
  %shift.negative.check = icmp slt i64 %y, 0, !dbg !352
  br i1 %shift.negative.check, label %shift.negative, label %shift.too.large, !dbg !352

shift.negative:                                   ; preds = %shift.overshift
  call void @"rt$CreateArithmeticException_msg.cold.$const_cjstring.2TIc0INYn5u"(), !dbg !352
  unreachable, !dbg !352

shift.too.large:                                  ; preds = %shift.overshift
  call void @"rt$CreateArithmeticException_msg.cold.$const_cjstring.fN0Mi1RbuMl"(), !dbg !352
  unreachable, !dbg !352

shift.ok:                                         ; preds = %bb0
  %trunc = trunc i64 %y to i16, !dbg !352
  %lshr = lshr i16 %x, %trunc, !dbg !352
  ret i16 %lshr, !dbg !352
}

define noundef i32 @_CN2tv6sparseHi(i32 noundef %x) #12 gc "cangjie" personality ptr @"__cj_personality_v0$" !dbg !353 !ReflectionFunc !172 {
allocas:
  br label %bb0

bb0:                                              ; preds = %allocas
  %sextortrunc = sext i32 %x to i64, !dbg !354
  switch i64 %sextortrunc, label %bb8 [
    i64 5, label %bb4
    i64 9, label %bb5
    i64 11, label %bb6
    i64 19, label %bb7
    i64 -3, label %bb3
  ], !dbg !355

bb8:                                              ; preds = %bb0
  br label %bb2, !dbg !356

bb2:                                              ; preds = %bb3, %bb7, %bb6, %bb5, %bb4, %bb8
  %alloca1.0 = phi i32 [ %x, %bb8 ], [ %Sub, %bb4 ], [ %Mul, %bb5 ], [ %Mul2, %bb6 ], [ %Add, %bb7 ], [ %Add3, %bb3 ], !dbg !358
  ret i32 %alloca1.0, !dbg !355

bb4:                                              ; preds = %bb0
  %Sub = sub i32 %x, 1, !dbg !359
  br label %bb2, !dbg !361

bb5:                                              ; preds = %bb0
  %Mul = mul i32 %x, 2, !dbg !362
  br label %bb2, !dbg !364

bb6:                                              ; preds = %bb0
  %Mul2 = mul i32 %x, 3, !dbg !365
  br label %bb2, !dbg !367

bb7:                                              ; preds = %bb0
  %Add = add i32 %x, 4, !dbg !368
  br label %bb2, !dbg !370

bb3:                                              ; preds = %bb0
  %Add3 = add i32 %x, 1, !dbg !371
  br label %bb2, !dbg !373
}

define noundef i64 @_CN2tv6widenUHt(i16 noundef %x) #12 gc "cangjie" personality ptr @"__cj_personality_v0$" !dbg !374 !ReflectionFunc !174 {
allocas:
  br label %bb0

bb0:                                              ; preds = %allocas
  %zextortrunc = zext i16 %x to i64, !dbg !375
  ret i64 %zextortrunc, !dbg !375
}

define noundef i8 @_CN2tv7addByteHaa(i8 noundef %x, i8 noundef %y) #12 gc "cangjie" personality ptr @"__cj_personality_v0$" !dbg !376 !ReflectionFunc !176 {
allocas:
  br label %bb0

bb0:                                              ; preds = %allocas
  %Add = add i8 %x, %y, !dbg !377
  ret i8 %Add, !dbg !377
}

define noundef i1 @_CN2tv7atLeastHmm(i64 noundef %x, i64 noundef %y) #12 gc "cangjie" personality ptr @"__cj_personality_v0$" !dbg !378 !ReflectionFunc !177 {
allocas:
  br label %bb0

bb0:                                              ; preds = %allocas
  %GE = icmp uge i64 %x, %y, !dbg !379
  ret i1 %GE, !dbg !379
}

define noundef i16 @_CN2tv7narrowSHj(i32 noundef %x) #12 gc "cangjie" personality ptr @"__cj_personality_v0$" !dbg !380 !ReflectionFunc !179 {
allocas:
  br label %bb0

bb0:                                              ; preds = %allocas
  %zextortrunc = trunc i32 %x to i16, !dbg !381
  ret i16 %zextortrunc, !dbg !381
}

define noundef i32 @_CN2tv7optWordHNNat6OptionIiE(ptr noalias %x) #12 gc "cangjie" personality ptr @"__cj_personality_v0$" !dbg !382 !ReflectionFunc !181 !cj.param.layouts !383 {
allocas:
  br label %bb0

bb0:                                              ; preds = %allocas
  %0 = getelementptr inbounds nuw %"enum.std.core:Option<Int32>", ptr %x, i32 0, i32 0, !dbg !384
  %1 = load i1, ptr %0, align 1, !dbg !384
  %Equal = icmp eq i1 %1, false, !dbg !385
  br i1 %Equal, label %bb5, label %bb3, !dbg !387

bb5:                                              ; preds = %bb0
  %2 = getelementptr inbounds nuw %"enum.std.core:Option<Int32>", ptr %x, i32 0, i32 1, !dbg !384
  %3 = load i32, ptr %2, align 1, !dbg !384
  %Add = add i32 %3, 1, !dbg !388
  br label %bb2, !dbg !390

bb2:                                              ; preds = %bb9, %bb3, %bb5
  %alloca1.0 = phi i32 [ %Add, %bb5 ], [ 0, %bb9 ], [ undef, %bb3 ]
  ret i32 %alloca1.0, !dbg !391

bb3:                                              ; preds = %bb0
  %4 = getelementptr inbounds nuw %"enum.std.core:Option<Int32>", ptr %x, i32 0, i32 0, !dbg !384
  %5 = load i1, ptr %4, align 1, !dbg !384
  %Equal2 = icmp eq i1 %5, true, !dbg !385
  br i1 %Equal2, label %bb9, label %bb2, !dbg !387

bb9:                                              ; preds = %bb3
  br label %bb2, !dbg !392
}

define noundef i64 @_CN2tv7productHll(i64 noundef %x, i64 noundef %y) #12 gc "cangjie" personality ptr @"__cj_personality_v0$" !dbg !394 !ReflectionFunc !184 {
allocas:
  br label %bb0

bb0:                                              ; preds = %allocas
  %Mul = mul i64 %x, %y, !dbg !395
  ret i64 %Mul, !dbg !395
}

define noundef i16 @_CN2tv7subWordHtt(i16 noundef %x, i16 noundef %y) #12 gc "cangjie" personality ptr @"__cj_personality_v0$" !dbg !396 !ReflectionFunc !185 {
allocas:
  br label %bb0

bb0:                                              ; preds = %allocas
  %Sub = sub i16 %x, %y, !dbg !397
  ret i16 %Sub, !dbg !397
}

; Function Attrs: inlinehint
define noundef i32 @_CN2tv8quotientHii(i32 noundef %x, i32 noundef %y) #14 gc "cangjie" personality ptr @"__cj_personality_v0$" !dbg !398 !ReflectionFunc !186 {
allocas:
  br label %bb0

bb0:                                              ; preds = %allocas
  %div.min = icmp eq i32 %x, -2147483648, !dbg !399
  %div.neg.one = icmp eq i32 %y, -1, !dbg !399
  %0 = and i1 %div.min, %div.neg.one, !dbg !399
  %1 = call i1 @llvm.expect.i1(i1 %0, i1 false), !dbg !399
  br i1 %1, label %overflow, label %normal, !dbg !399

normal:                                           ; preds = %bb0
  %div.zero = icmp eq i32 %y, 0, !dbg !399
  br i1 %div.zero, label %divisorIs0, label %divisorIsNot0, !dbg !399, !prof !234

divisorIs0:                                       ; preds = %normal
  call void @"rt$CreateArithmeticException_msg.cold.$const_cjstring.c-J6RJj+YQj"(), !dbg !399
  unreachable, !dbg !399

divisorIsNot0:                                    ; preds = %normal
  %div = sdiv i32 %x, %y, !dbg !399
  br label %end, !dbg !399

overflow:                                         ; preds = %bb0
  br label %end, !dbg !399

end:                                              ; preds = %overflow, %divisorIsNot0
  %.0 = phi i32 [ -2147483648, %overflow ], [ %div, %divisorIsNot0 ], !dbg !399
  ret i32 %.0, !dbg !399
}

; Function Attrs: nocallback nofree nosync nounwind willreturn memory(none)
declare i1 @llvm.expect.i1(i1, i1) #19

; Function Attrs: cold minsize noinline noreturn optsize
define internal void @"rt$CreateArithmeticException_msg.cold.$const_cjstring.c-J6RJj+YQj"() #15 gc "cangjie" personality ptr @"__cj_personality_v0$" {
allocas:
  %string.literal = alloca %"record.std.core:String", align 8
  call void @llvm.cj.memset.p0(ptr align 8 %string.literal, i8 0, i64 16, i1 false)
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
  call void @llvm.cj.throw.exception(ptr addrspace(1) %exception) #35
  unreachable
}

define noundef i64 @_CN2tv8toSignedHj(i32 noundef %x) #12 gc "cangjie" personality ptr @"__cj_personality_v0$" !dbg !400 !ReflectionFunc !187 {
allocas:
  br label %bb0

bb0:                                              ; preds = %allocas
  %zextortrunc = zext i32 %x to i64, !dbg !401
  ret i64 %zextortrunc, !dbg !401
}

define noundef i1 @_CN2tv9differentHii(i32 noundef %x, i32 noundef %y) #12 gc "cangjie" personality ptr @"__cj_personality_v0$" !dbg !402 !ReflectionFunc !188 {
allocas:
  br label %bb0

bb0:                                              ; preds = %allocas
  %NotEqual = icmp ne i32 %x, %y, !dbg !403
  ret i1 %NotEqual, !dbg !403
}

define noundef i1 @_CN2tv9noneFirstHNNat6OptionICNat6ObjectEE(ptr addrspace(1) %x) #12 gc "cangjie" personality ptr @"__cj_personality_v0$" !dbg !404 !ReflectionFunc !189 {
allocas:
  br label %bb0

bb0:                                              ; preds = %allocas
  %0 = icmp eq ptr addrspace(1) %x, null, !dbg !405
  %Equal = icmp eq i1 %0, true, !dbg !406
  br i1 %Equal, label %bb4, label %bb3, !dbg !408

bb4:                                              ; preds = %bb0
  br label %bb2, !dbg !409

bb2:                                              ; preds = %bb9, %bb3, %bb4
  %alloca1.0 = phi i1 [ true, %bb4 ], [ false, %bb9 ], [ undef, %bb3 ]
  ret i1 %alloca1.0, !dbg !411

bb3:                                              ; preds = %bb0
  %1 = icmp eq ptr addrspace(1) %x, null, !dbg !405
  %Equal2 = icmp eq i1 %1, false, !dbg !406
  br i1 %Equal2, label %bb9, label %bb2, !dbg !408

bb9:                                              ; preds = %bb3
  br label %bb2, !dbg !412
}

; Function Attrs: inlinehint
define noundef i64 @_CN2tv9quotientUHmm(i64 noundef %x, i64 noundef %y) #14 gc "cangjie" personality ptr @"__cj_personality_v0$" !dbg !414 !ReflectionFunc !190 {
allocas:
  br label %bb0

bb0:                                              ; preds = %allocas
  %div.zero = icmp eq i64 %y, 0, !dbg !415
  br i1 %div.zero, label %divisorIs0, label %divisorIsNot0, !dbg !415, !prof !234

divisorIs0:                                       ; preds = %bb0
  call void @"rt$CreateArithmeticException_msg.cold.$const_cjstring.c-J6RJj+YQj"(), !dbg !415
  unreachable, !dbg !415

divisorIsNot0:                                    ; preds = %bb0
  %div = udiv i64 %x, %y, !dbg !415
  ret i64 %div, !dbg !415
}

define noundef i32 @_CN2tv9roundTripHl(i64 noundef %x) #12 gc "cangjie" personality ptr @"__cj_personality_v0$" !dbg !416 !ReflectionFunc !191 {
allocas:
  br label %bb0

bb0:                                              ; preds = %allocas
  %sextortrunc = trunc i64 %x to i8, !dbg !417
  %sextortrunc1 = sext i8 %sextortrunc to i32, !dbg !418
  ret i32 %sextortrunc1, !dbg !418
}

define noundef i32 @_CN2tv9tokenKindHNNY_5TokenE(ptr noalias %x) #12 gc "cangjie" personality ptr @"__cj_personality_v0$" !dbg !419 !ReflectionFunc !192 {
allocas:
  br label %bb0

bb0:                                              ; preds = %allocas
  %0 = load i32, ptr %x, align 1, !dbg !420, !range !299
  switch i32 %0, label %bb6 [
    i32 0, label %bb3
    i32 1, label %bb4
    i32 2, label %bb5
  ], !dbg !420

bb6:                                              ; preds = %bb0
  ret i32 undef, !dbg !420

bb3:                                              ; preds = %bb0
  br label %bb2, !dbg !420

bb2:                                              ; preds = %bb5, %bb4, %bb3
  %alloca1.0 = phi i32 [ 9, %bb3 ], [ 8, %bb4 ], [ 7, %bb5 ], !dbg !421
  ret i32 %alloca1.0, !dbg !422

bb4:                                              ; preds = %bb0
  br label %bb2, !dbg !420

bb5:                                              ; preds = %bb0
  br label %bb2, !dbg !420
}

define internal nonnull align 8 dereferenceable(48) ptr addrspace(1) @"_CNat13ArrayIteratorICNat17StackTraceElementEE6<init>HRNat5ArrayIY2_E"(ptr addrspace(1) noalias nonnull align 8 dereferenceable(48) %this, ptr noalias readonly captures(none) dereferenceable(24) %data, ptr %outerTI) #12 gc "cangjie" personality ptr @"__cj_personality_v0$" !dbg !423 !cj.param.layouts !425 {
allocas:
  br label %bb0

bb0:                                              ; preds = %allocas
  br label %bb01, !dbg !426

bb01:                                             ; preds = %bb0
  br label %bb1, !dbg !426

bb1:                                              ; preds = %bb01
  %0 = getelementptr ptr, ptr addrspace(1) %this, i32 1, !dbg !427
  %store.elem.addr = getelementptr inbounds nuw %"ObjLayout.std.core:ArrayIterator<T>", ptr addrspace(1) %0, i32 0, i32 0, !dbg !427
  call void @llvm.cj.gcwrite.struct.p0.i64(ptr addrspace(1) %this, ptr addrspace(1) %store.elem.addr, ptr %data, i64 24), !dbg !427, !AggType !60
  %field = getelementptr inbounds nuw %"record.std.core:Array<T>", ptr %data, i32 0, i32 2, !dbg !428
  %1 = load i64, ptr %field, align 1, !dbg !428, !range !429
  %2 = getelementptr ptr, ptr addrspace(1) %this, i32 1, !dbg !430
  %store.elem.addr2 = getelementptr inbounds nuw %"ObjLayout.std.core:ArrayIterator<T>", ptr addrspace(1) %2, i32 0, i32 1, !dbg !430
  store i64 %1, ptr addrspace(1) %store.elem.addr2, align 8, !dbg !430
  %3 = getelementptr ptr, ptr addrspace(1) %this, i32 1, !dbg !431
  %store.elem.addr3 = getelementptr inbounds nuw %"ObjLayout.std.core:ArrayIterator<T>", ptr addrspace(1) %3, i32 0, i32 2, !dbg !431
  store i64 0, ptr addrspace(1) %store.elem.addr3, align 8, !dbg !431
  ret ptr addrspace(1) %this, !dbg !432
}

; Function Attrs: nounwind willreturn memory(argmem: readwrite)
declare void @llvm.cj.gcwrite.struct.p0.i64(ptr addrspace(1), ptr addrspace(1) noalias writeonly captures(none), ptr noalias readonly captures(none), i64) #20

; Function Attrs: inlinehint
define internal void @"_CNat13ArrayIteratorIG_E4nextHv$devirt$2056$Ptv"(ptr noalias writable sret(%"enum.std.core:Option<Int64>") %0, ptr addrspace(1) align 8 dereferenceable_or_null(48) %this) #14 gc "cangjie" personality ptr @"__cj_personality_v0$" !dbg !433 {
allocas:
  %1 = alloca %"record.std.core:Array<T>", align 8
  call void @llvm.cj.memset.p0(ptr align 8 %1, i8 0, i64 24, i1 false)
  %call.sret = alloca %"record.std.core:String", align 8
  call void @llvm.cj.memset.p0(ptr align 8 %call.sret, i8 0, i64 16, i1 false)
  %enum.val = alloca %"enum.std.core:Option<Int64>", align 8
  %enum.val10 = alloca %"enum.std.core:Option<Int64>", align 8
  br label %bb0

bb0:                                              ; preds = %allocas
  %2 = getelementptr ptr, ptr addrspace(1) %this, i32 1, !dbg !434
  %gep = getelementptr inbounds nuw %"ObjLayout.std.core:ArrayIterator<T>", ptr addrspace(1) %2, i32 0, i32 2, !dbg !434
  %3 = load i64, ptr addrspace(1) %gep, align 8, !dbg !434
  %4 = getelementptr ptr, ptr addrspace(1) %this, i32 1, !dbg !435
  %gep2 = getelementptr inbounds nuw %"ObjLayout.std.core:ArrayIterator<T>", ptr addrspace(1) %4, i32 0, i32 1, !dbg !435
  %5 = load i64, ptr addrspace(1) %gep2, align 8, !dbg !435, !cj.final !7
  %LT = icmp slt i64 %3, %5, !dbg !434
  br i1 %LT, label %bb3, label %bb5, !dbg !436

bb3:                                              ; preds = %bb0
  %6 = getelementptr ptr, ptr addrspace(1) %this, i32 1, !dbg !437
  %gep3 = getelementptr inbounds nuw %"ObjLayout.std.core:ArrayIterator<T>", ptr addrspace(1) %6, i32 0, i32 0, !dbg !437
  %7 = getelementptr inbounds nuw %"record.std.core:Array<T>", ptr addrspace(1) %gep3, i32 0, i32 0, !dbg !437
  %gcread.ref = load ptr addrspace(1), ptr addrspace(1) %7, align 8, !dbg !437
  %8 = getelementptr inbounds nuw %"record.std.core:Array<T>", ptr %1, i32 0, i32 0, !dbg !437
  store ptr addrspace(1) %gcread.ref, ptr %8, align 8, !dbg !437
  %9 = getelementptr inbounds nuw %"record.std.core:Array<T>", ptr addrspace(1) %gep3, i32 0, i32 1, !dbg !437
  %10 = load i64, ptr addrspace(1) %9, align 8, !dbg !437
  %11 = getelementptr inbounds nuw %"record.std.core:Array<T>", ptr %1, i32 0, i32 1, !dbg !437
  store i64 %10, ptr %11, align 8, !dbg !437
  %12 = getelementptr inbounds nuw %"record.std.core:Array<T>", ptr addrspace(1) %gep3, i32 0, i32 2, !dbg !437
  %13 = load i64, ptr addrspace(1) %12, align 8, !dbg !437, !range !429
  %14 = getelementptr inbounds nuw %"record.std.core:Array<T>", ptr %1, i32 0, i32 2, !dbg !437
  store i64 %13, ptr %14, align 8, !dbg !437
  %15 = getelementptr ptr, ptr addrspace(1) %this, i32 1, !dbg !438
  %gep4 = getelementptr inbounds nuw %"ObjLayout.std.core:ArrayIterator<T>", ptr addrspace(1) %15, i32 0, i32 2, !dbg !438
  %16 = load i64, ptr addrspace(1) %gep4, align 8, !dbg !438
  %field = getelementptr inbounds nuw %"record.std.core:Array<T>", ptr %1, i32 0, i32 2, !dbg !437
  %17 = load i64, ptr %field, align 8, !dbg !437, !range !429
  %GE = icmp uge i64 %16, %17, !dbg !437
  br i1 %GE, label %bb31, label %bb2, !dbg !437, !prof !234

bb31:                                             ; preds = %bb3
  %field5 = getelementptr inbounds nuw %"record.std.core:Array<T>", ptr %1, i32 0, i32 2, !dbg !437
  %18 = load i64, ptr %field5, align 8, !dbg !437, !range !429
  call void @"_CNatUarray$37arrayIndexOutOfBoundsExceptionMessageHll"(ptr noalias writable sret(%"record.std.core:String") %call.sret, i64 %18, i64 %16), !dbg !437
  %class.alloc = call noalias ptr addrspace(1) @llvm.cj.malloc.object(ptr @"std.core:IndexOutOfBoundsException.ti", i32 56), !dbg !437
  %call = call ptr addrspace(1) @"_CNat25IndexOutOfBoundsException6<init>HRNat6StringE"(ptr addrspace(1) %class.alloc, ptr %call.sret, ptr @"std.core:IndexOutOfBoundsException.ti"), !dbg !437
  call void @llvm.cj.throw.exception(ptr addrspace(1) %call) #35, !dbg !437
  unreachable, !dbg !437

bb2:                                              ; preds = %bb3
  %field6 = getelementptr inbounds nuw %"record.std.core:Array<T>", ptr %1, i32 0, i32 0, !dbg !437
  %19 = load ptr addrspace(1), ptr %field6, align 8, !dbg !437
  %field7 = getelementptr inbounds nuw %"record.std.core:Array<T>", ptr %1, i32 0, i32 1, !dbg !437
  %20 = load i64, ptr %field7, align 8, !dbg !437, !range !429
  %Add = add i64 %20, %16, !dbg !437
  %21 = getelementptr inbounds ptr, ptr addrspace(1) %19, i32 1, !dbg !437
  %arr.idx.get.gep = getelementptr inbounds %ArrayLayout.Int64, ptr addrspace(1) %21, i32 0, i32 1, i64 %Add, !dbg !437
  %arr.idx.get = load i64, ptr addrspace(1) %arr.idx.get.gep, align 1, !dbg !437
  %22 = getelementptr inbounds nuw %"enum.std.core:Option<Int64>", ptr %enum.val, i32 0, i32 0, !dbg !439
  store i1 false, ptr %22, align 8, !dbg !439
  %23 = getelementptr inbounds nuw %"enum.std.core:Option<Int64>", ptr %enum.val, i32 0, i32 1, !dbg !439
  store i64 %arr.idx.get, ptr %23, align 8, !dbg !439
  %24 = getelementptr ptr, ptr addrspace(1) %this, i32 1, !dbg !440
  %gep8 = getelementptr inbounds nuw %"ObjLayout.std.core:ArrayIterator<T>", ptr addrspace(1) %24, i32 0, i32 2, !dbg !440
  %25 = load i64, ptr addrspace(1) %gep8, align 8, !dbg !440
  %Add9 = add i64 %25, 1, !dbg !441
  %26 = getelementptr ptr, ptr addrspace(1) %this, i32 1, !dbg !440
  %store.elem.addr = getelementptr inbounds nuw %"ObjLayout.std.core:ArrayIterator<T>", ptr addrspace(1) %26, i32 0, i32 2, !dbg !440
  store i64 %Add9, ptr addrspace(1) %store.elem.addr, align 8, !dbg !440
  call void @llvm.cj.copy.no.ref.struct.i64(ptr %0, ptr %enum.val, i64 16), !AggType !78
  ret void, !dbg !440

bb5:                                              ; preds = %bb0
  %27 = getelementptr inbounds nuw %"enum.std.core:Option<Int64>", ptr %enum.val10, i32 0, i32 0, !dbg !442
  store i1 true, ptr %27, align 8, !dbg !442
  %28 = getelementptr inbounds nuw %"enum.std.core:Option<Int64>", ptr %enum.val10, i32 0, i32 1, !dbg !442
  store i64 0, ptr %28, align 8, !dbg !442
  call void @llvm.cj.copy.no.ref.struct.i64(ptr %0, ptr %enum.val10, i64 16), !AggType !78
  ret void, !dbg !440
}

define available_externally void @"_CNatUarray$37arrayIndexOutOfBoundsExceptionMessageHll"(ptr noalias writable sret(%"record.std.core:String") %0, i64 noundef %arraySize, i64 noundef %index) #12 gc "cangjie" !dbg !443 !LinkageType !445 {
allocas:
  %call.sret = alloca %Unit.Type, align 8
  %string.literal = alloca %"record.std.core:String", align 8
  call void @llvm.cj.memset.p0(ptr align 8 %string.literal, i8 0, i64 16, i1 false)
  %string.literal2 = alloca %"record.std.core:String", align 8
  call void @llvm.cj.memset.p0(ptr align 8 %string.literal2, i8 0, i64 16, i1 false)
  %string.literal5 = alloca %"record.std.core:String", align 8
  call void @llvm.cj.memset.p0(ptr align 8 %string.literal5, i8 0, i64 16, i1 false)
  br label %bb0

bb0:                                              ; preds = %allocas
  %class.alloc = call noalias ptr addrspace(1) @llvm.cj.malloc.object(ptr @"std.core:StringBuilder.ti", i32 32), !dbg !446
  %call = call ptr addrspace(1) @"_CNat13StringBuilder6<init>Hl"(ptr addrspace(1) %class.alloc, i64 75, ptr @"std.core:StringBuilder.ti"), !dbg !446
  %1 = call ptr addrspace(1) @llvm.cj.gcread.static.ref(ptr @.cjstring.backing), !dbg !447
  %2 = getelementptr inbounds nuw %"record.std.core:String", ptr %string.literal, i32 0, i32 0, !dbg !447
  store ptr addrspace(1) %1, ptr %2, align 8, !dbg !447
  %3 = load i32, ptr getelementptr inbounds nuw (%"record.std.core:String", ptr @"$const_cjstring.2ZHBCuo3aLV", i32 0, i32 1), align 1, !dbg !447
  %4 = getelementptr inbounds nuw %"record.std.core:String", ptr %string.literal, i32 0, i32 1, !dbg !447
  store i32 %3, ptr %4, align 8, !dbg !447
  %5 = getelementptr inbounds nuw %"record.std.core:String", ptr %string.literal, i32 0, i32 2, !dbg !447
  store i32 31, ptr %5, align 4, !dbg !447
  call void @_CNat13StringBuilder6appendHRNat6StringE(ptr noalias writable sret(%Unit.Type) %call.sret, ptr addrspace(1) %call, ptr %string.literal, ptr @"std.core:StringBuilder.ti"), !dbg !447
  call void @_CNat13StringBuilder6appendHl(ptr noalias writable sret(%Unit.Type) %call.sret, ptr addrspace(1) %call, i64 %index, ptr @"std.core:StringBuilder.ti"), !dbg !448
  %6 = call ptr addrspace(1) @llvm.cj.gcread.static.ref(ptr @.cjstring.backing), !dbg !449
  %7 = getelementptr inbounds nuw %"record.std.core:String", ptr %string.literal2, i32 0, i32 0, !dbg !449
  store ptr addrspace(1) %6, ptr %7, align 8, !dbg !449
  %8 = load i32, ptr getelementptr inbounds nuw (%"record.std.core:String", ptr @"$const_cjstring.2SRLaC8vdDF", i32 0, i32 1), align 1, !dbg !449
  %9 = getelementptr inbounds nuw %"record.std.core:String", ptr %string.literal2, i32 0, i32 1, !dbg !449
  store i32 %8, ptr %9, align 8, !dbg !449
  %10 = getelementptr inbounds nuw %"record.std.core:String", ptr %string.literal2, i32 0, i32 2, !dbg !449
  store i32 22, ptr %10, align 4, !dbg !449
  call void @_CNat13StringBuilder6appendHRNat6StringE(ptr noalias writable sret(%Unit.Type) %call.sret, ptr addrspace(1) %call, ptr %string.literal2, ptr @"std.core:StringBuilder.ti"), !dbg !449
  call void @_CNat13StringBuilder6appendHl(ptr noalias writable sret(%Unit.Type) %call.sret, ptr addrspace(1) %call, i64 %arraySize, ptr @"std.core:StringBuilder.ti"), !dbg !450
  %11 = call ptr addrspace(1) @llvm.cj.gcread.static.ref(ptr @.cjstring.backing), !dbg !451
  %12 = getelementptr inbounds nuw %"record.std.core:String", ptr %string.literal5, i32 0, i32 0, !dbg !451
  store ptr addrspace(1) %11, ptr %12, align 8, !dbg !451
  %13 = load i32, ptr getelementptr inbounds nuw (%"record.std.core:String", ptr @"$const_cjstring.eQR+XJ4ePVG", i32 0, i32 1), align 1, !dbg !451
  %14 = getelementptr inbounds nuw %"record.std.core:String", ptr %string.literal5, i32 0, i32 1, !dbg !451
  store i32 %13, ptr %14, align 8, !dbg !451
  %15 = getelementptr inbounds nuw %"record.std.core:String", ptr %string.literal5, i32 0, i32 2, !dbg !451
  store i32 2, ptr %15, align 4, !dbg !451
  call void @_CNat13StringBuilder6appendHRNat6StringE(ptr noalias writable sret(%Unit.Type) %call.sret, ptr addrspace(1) %call, ptr %string.literal5, ptr @"std.core:StringBuilder.ti"), !dbg !451
  call void @_CNat13StringBuilder8toStringHv(ptr noalias writable sret(%"record.std.core:String") %0, ptr addrspace(1) %call, ptr @"std.core:StringBuilder.ti"), !dbg !446
  ret void, !dbg !452
}

declare ptr addrspace(1) @llvm.cj.malloc.object(ptr, i32)

define available_externally nonnull align 8 dereferenceable(64) ptr addrspace(1) @"_CNat25IndexOutOfBoundsException6<init>HRNat6StringE"(ptr addrspace(1) noalias nonnull align 8 dereferenceable(64) %this, ptr noalias readonly captures(none) %message, ptr %outerTI) #12 gc "cangjie" !dbg !453 !cj.param.layouts !455 !LinkageType !445 {
allocas:
  br label %bb0

bb0:                                              ; preds = %allocas
  %call = call ptr addrspace(1) @"_CNat9Exception6<init>HRNat6StringE"(ptr addrspace(1) %this, ptr %message, ptr @"std.core:Exception.ti"), !dbg !456
  ret ptr addrspace(1) %call, !dbg !457
}

; Function Attrs: nounwind memory(argmem: readwrite)
declare void @llvm.cj.copy.no.ref.struct.i64(ptr writeonly captures(none), ptr readonly captures(none), i64) #21

define internal nonnull align 8 dereferenceable(48) ptr addrspace(1) @"_CNat13ArrayIteratorIhE6<init>HRNat5ArrayIhE"(ptr addrspace(1) noalias nonnull align 8 dereferenceable(48) %this, ptr noalias readonly captures(none) dereferenceable(24) %data, ptr %outerTI) #12 gc "cangjie" personality ptr @"__cj_personality_v0$" !dbg !458 !cj.param.layouts !425 {
allocas:
  br label %bb0

bb0:                                              ; preds = %allocas
  br label %bb01, !dbg !459

bb01:                                             ; preds = %bb0
  br label %bb1, !dbg !459

bb1:                                              ; preds = %bb01
  %0 = getelementptr ptr, ptr addrspace(1) %this, i32 1, !dbg !460
  %store.elem.addr = getelementptr inbounds nuw %"ObjLayout.std.core:ArrayIterator<T>", ptr addrspace(1) %0, i32 0, i32 0, !dbg !460
  call void @llvm.cj.gcwrite.struct.p0.i64(ptr addrspace(1) %this, ptr addrspace(1) %store.elem.addr, ptr %data, i64 24), !dbg !460, !AggType !60
  %field = getelementptr inbounds nuw %"record.std.core:Array<T>", ptr %data, i32 0, i32 2, !dbg !461
  %1 = load i64, ptr %field, align 1, !dbg !461, !range !429
  %2 = getelementptr ptr, ptr addrspace(1) %this, i32 1, !dbg !462
  %store.elem.addr2 = getelementptr inbounds nuw %"ObjLayout.std.core:ArrayIterator<T>", ptr addrspace(1) %2, i32 0, i32 1, !dbg !462
  store i64 %1, ptr addrspace(1) %store.elem.addr2, align 8, !dbg !462
  %3 = getelementptr ptr, ptr addrspace(1) %this, i32 1, !dbg !463
  %store.elem.addr3 = getelementptr inbounds nuw %"ObjLayout.std.core:ArrayIterator<T>", ptr addrspace(1) %3, i32 0, i32 2, !dbg !463
  store i64 0, ptr addrspace(1) %store.elem.addr3, align 8, !dbg !463
  ret ptr addrspace(1) %this, !dbg !464
}

define internal nonnull align 8 dereferenceable(48) ptr addrspace(1) @"_CNat13ArrayIteratorIlE6<init>HRNat5ArrayIlE"(ptr addrspace(1) noalias nonnull align 8 dereferenceable(48) %this, ptr noalias readonly captures(none) dereferenceable(24) %data, ptr %outerTI) #12 gc "cangjie" personality ptr @"__cj_personality_v0$" !dbg !465 !cj.param.layouts !425 {
allocas:
  br label %bb0

bb0:                                              ; preds = %allocas
  br label %bb01, !dbg !466

bb01:                                             ; preds = %bb0
  br label %bb1, !dbg !466

bb1:                                              ; preds = %bb01
  %0 = getelementptr ptr, ptr addrspace(1) %this, i32 1, !dbg !467
  %store.elem.addr = getelementptr inbounds nuw %"ObjLayout.std.core:ArrayIterator<T>", ptr addrspace(1) %0, i32 0, i32 0, !dbg !467
  call void @llvm.cj.gcwrite.struct.p0.i64(ptr addrspace(1) %this, ptr addrspace(1) %store.elem.addr, ptr %data, i64 24), !dbg !467, !AggType !60
  %field = getelementptr inbounds nuw %"record.std.core:Array<T>", ptr %data, i32 0, i32 2, !dbg !468
  %1 = load i64, ptr %field, align 1, !dbg !468, !range !429
  %2 = getelementptr ptr, ptr addrspace(1) %this, i32 1, !dbg !469
  %store.elem.addr2 = getelementptr inbounds nuw %"ObjLayout.std.core:ArrayIterator<T>", ptr addrspace(1) %2, i32 0, i32 1, !dbg !469
  store i64 %1, ptr addrspace(1) %store.elem.addr2, align 8, !dbg !469
  %3 = getelementptr ptr, ptr addrspace(1) %this, i32 1, !dbg !470
  %store.elem.addr3 = getelementptr inbounds nuw %"ObjLayout.std.core:ArrayIterator<T>", ptr addrspace(1) %3, i32 0, i32 2, !dbg !470
  store i64 0, ptr addrspace(1) %store.elem.addr3, align 8, !dbg !470
  ret ptr addrspace(1) %this, !dbg !471
}

define internal nonnull align 8 dereferenceable(40) ptr addrspace(1) @"_CNat13RangeIteratorIlE6<init>Hlllb"(ptr addrspace(1) noalias nonnull align 8 dereferenceable(40) %this, i64 noundef %first, i64 noundef %last, i64 noundef %step, i1 noundef %isEmpty, ptr %outerTI) #12 gc "cangjie" personality ptr @"__cj_personality_v0$" !dbg !472 {
allocas:
  br label %bb0

bb0:                                              ; preds = %allocas
  br label %bb01, !dbg !474

bb01:                                             ; preds = %bb0
  br label %bb1, !dbg !474

bb1:                                              ; preds = %bb01
  %0 = getelementptr ptr, ptr addrspace(1) %this, i32 1, !dbg !475
  %store.elem.addr = getelementptr inbounds nuw %"ObjLayout.std.core:RangeIterator<Int64>", ptr addrspace(1) %0, i32 0, i32 0, !dbg !475
  store i64 %last, ptr addrspace(1) %store.elem.addr, align 8, !dbg !475
  %1 = getelementptr ptr, ptr addrspace(1) %this, i32 1, !dbg !476
  %store.elem.addr2 = getelementptr inbounds nuw %"ObjLayout.std.core:RangeIterator<Int64>", ptr addrspace(1) %1, i32 0, i32 1, !dbg !476
  store i64 %step, ptr addrspace(1) %store.elem.addr2, align 8, !dbg !476
  %2 = getelementptr ptr, ptr addrspace(1) %this, i32 1, !dbg !477
  %store.elem.addr3 = getelementptr inbounds nuw %"ObjLayout.std.core:RangeIterator<Int64>", ptr addrspace(1) %2, i32 0, i32 2, !dbg !477
  store i64 %first, ptr addrspace(1) %store.elem.addr3, align 8, !dbg !477
  %Not = xor i1 %isEmpty, true, !dbg !478
  %3 = getelementptr ptr, ptr addrspace(1) %this, i32 1, !dbg !479
  %store.elem.addr4 = getelementptr inbounds nuw %"ObjLayout.std.core:RangeIterator<Int64>", ptr addrspace(1) %3, i32 0, i32 3, !dbg !479
  store i1 %Not, ptr addrspace(1) %store.elem.addr4, align 8, !dbg !479
  ret ptr addrspace(1) %this, !dbg !480
}

define internal noundef i64 @_CNat3minIlHllRNat5ArrayIlE(i64 noundef %a, i64 noundef %b, ptr noalias readonly captures(none) dereferenceable(24) %others) #12 gc "cangjie" personality ptr @"__cj_personality_v0$" !dbg !481 !cj.param.layouts !483 {
allocas:
  %call.sret = alloca %"enum.std.core:Option<Int64>", align 8
  br label %bb0

bb0:                                              ; preds = %allocas
  %LT = icmp slt i64 %a, %b, !dbg !484
  br i1 %LT, label %bb3, label %bb4, !dbg !485

bb3:                                              ; preds = %bb0
  br label %bb2, !dbg !486

bb2:                                              ; preds = %bb4, %bb3
  %alloca3.0 = phi i64 [ %a, %bb3 ], [ %b, %bb4 ], !dbg !485
  %field = getelementptr inbounds nuw %"record.std.core:Array<T>", ptr %others, i32 0, i32 2, !dbg !487
  %0 = load i64, ptr %field, align 1, !dbg !487, !range !429
  %Equal = icmp eq i64 %0, 0, !dbg !487
  br i1 %Equal, label %bb6, label %bb01, !dbg !488

bb6:                                              ; preds = %bb2
  ret i64 %alloca3.0, !dbg !486

bb01:                                             ; preds = %bb2
  %class.alloc = call noalias ptr addrspace(1) @llvm.cj.malloc.object(ptr @"std.core:ArrayIterator<Int64>.ti", i32 40), !dbg !489
  %call = call ptr addrspace(1) @"_CNat13ArrayIteratorIlE6<init>HRNat5ArrayIlE"(ptr addrspace(1) %class.alloc, ptr %others, ptr @"std.core:ArrayIterator<Int64>.ti"), !dbg !489
  br label %bb9, !dbg !486

bb9:                                              ; preds = %bb29, %bb20, %bb13, %bb01
  %min.0 = phi i64 [ %alloca3.0, %bb01 ], [ %6, %bb29 ], [ %min.0, %bb20 ], [ %min.0, %bb13 ], !dbg !490
  call void @"_CNat13ArrayIteratorIG_E4nextHv$devirt$2056$Ptv"(ptr noalias writable sret(%"enum.std.core:Option<Int64>") %call.sret, ptr addrspace(1) %call), !dbg !491
  %1 = getelementptr inbounds nuw %"enum.std.core:Option<Int64>", ptr %call.sret, i32 0, i32 0, !dbg !494
  %2 = load i1, ptr %1, align 8, !dbg !494
  %Equal4 = icmp eq i1 %2, true, !dbg !495
  br i1 %Equal4, label %bb10, label %bb13, !dbg !497

bb10:                                             ; preds = %bb9
  ret i64 %min.0, !dbg !486

bb13:                                             ; preds = %bb9
  %3 = getelementptr inbounds nuw %"enum.std.core:Option<Int64>", ptr %call.sret, i32 0, i32 0, !dbg !486
  %4 = load i1, ptr %3, align 8, !dbg !486
  %Equal5 = icmp eq i1 %4, false, !dbg !495
  br i1 %Equal5, label %bb20, label %bb9, !dbg !497

bb20:                                             ; preds = %bb13
  %5 = getelementptr inbounds nuw %"enum.std.core:Option<Int64>", ptr %call.sret, i32 0, i32 1, !dbg !494
  %6 = load i64, ptr %5, align 8, !dbg !494
  %GT = icmp sgt i64 %min.0, %6, !dbg !498
  br i1 %GT, label %bb29, label %bb9, !dbg !501

bb29:                                             ; preds = %bb20
  br label %bb9, !dbg !502

bb4:                                              ; preds = %bb0
  br label %bb2, !dbg !486
}

define internal void @"_CNat5ArrayICNat17StackTraceElementEE6<init>Hv"(ptr addrspace(1) noalias %this, ptr addrspace(1) %"$BP", ptr %outerTI) #13 gc "cangjie" personality ptr @"__cj_personality_v0$" !dbg !503 {
bb0:
  br label %bb1, !dbg !504

bb1:                                              ; preds = %bb0
  %store.elem.addr = getelementptr inbounds nuw %"record.std.core:Array<T>", ptr addrspace(1) %this, i32 0, i32 1, !dbg !505
  store i64 0, ptr addrspace(1) %store.elem.addr, align 1, !dbg !505
  %rawarray = call noalias ptr addrspace(1) @llvm.cj.malloc.array(ptr @"RawArray<std.core:StackTraceElement>.ti", i64 0, i64 8), !dbg !506
  %store.elem.addr1 = getelementptr inbounds nuw %"record.std.core:Array<T>", ptr addrspace(1) %this, i32 0, i32 0, !dbg !507
  call void (ptr addrspace(1), ptr addrspace(1), ptr addrspace(1), ...) @llvm.cj.gcwrite.ref(ptr addrspace(1) %rawarray, ptr addrspace(1) %"$BP", ptr addrspace(1) %store.elem.addr1, i32 1), !dbg !507
  %store.elem.addr2 = getelementptr inbounds nuw %"record.std.core:Array<T>", ptr addrspace(1) %this, i32 0, i32 2, !dbg !508
  store i64 0, ptr addrspace(1) %store.elem.addr2, align 1, !dbg !508
  ret void, !dbg !504
}

declare ptr addrspace(1) @llvm.cj.malloc.array(ptr, i64, i64)

; Function Attrs: nounwind willreturn memory(argmem: readwrite)
declare void @llvm.cj.gcwrite.ref(ptr addrspace(1), ptr addrspace(1) captures(none), ptr addrspace(1) captures(none), ...) #20

define internal void @_CNat5ArrayIhE10rangeSliceHRNat5RangeIlEl(ptr noalias writable sret(%"record.std.core:Array<T>") %0, ptr noalias readonly captures(none) dereferenceable(24) %this, ptr noalias readonly captures(none) %range, i64 noundef %_, ptr %outerTI) #12 gc "cangjie" personality ptr @"__cj_personality_v0$" !dbg !509 !cj.param.layouts !510 {
allocas:
  %call.sret = alloca %"record.std.core:String", align 8
  call void @llvm.cj.memset.p0(ptr align 8 %call.sret, i8 0, i64 16, i1 false)
  %call.sret2 = alloca %"Tuple<Int64,Int64>", align 8
  %call.sret13 = alloca %"record.std.core:String", align 8
  call void @llvm.cj.memset.p0(ptr align 8 %call.sret13, i8 0, i64 16, i1 false)
  %alloca = alloca %"record.std.core:Array<T>", align 8
  call void @llvm.cj.memset.p0(ptr align 8 %alloca, i8 0, i64 24, i1 false)
  %1 = alloca %"record.std.core:Array<T>", align 8
  call void @llvm.cj.memset.p0(ptr align 8 %1, i8 0, i64 24, i1 false)
  br label %bb0

bb0:                                              ; preds = %allocas
  %field = getelementptr inbounds nuw %"record.std.core:Range<Int64>", ptr %range, i32 0, i32 2, !dbg !511
  %2 = load i64, ptr %field, align 1, !dbg !511
  %NotEqual = icmp ne i64 %2, 1, !dbg !511
  br i1 %NotEqual, label %cold.raise, label %bb2, !dbg !512, !prof !234

cold.raise:                                       ; preds = %bb0
  call void @_CNat5ArrayIhE10rangeSliceHRNat5RangeIlEl.cold.raise.0(ptr %range), !dbg !513
  unreachable

bb2:                                              ; preds = %bb0
  call void @_CNat5ArrayIhE9normalizeHRNat5RangeIlE(ptr noalias writable sret(%"Tuple<Int64,Int64>") %call.sret2, ptr %this, ptr %range, ptr @"std.core:Array<UInt8>.ti"), !dbg !514
  %field3 = getelementptr inbounds nuw %"Tuple<Int64,Int64>", ptr %call.sret2, i32 0, i32 0, !dbg !515
  %start_ = load i64, ptr %field3, align 8, !dbg !515
  %field4 = getelementptr inbounds nuw %"Tuple<Int64,Int64>", ptr %call.sret2, i32 0, i32 1, !dbg !515
  %end_ = load i64, ptr %field4, align 8, !dbg !515
  %call5 = call i1 @_CNat5ArrayIhE7isLegalHll(ptr %this, i64 %start_, i64 %end_, ptr @"std.core:Array<UInt8>.ti"), !dbg !516
  %Not = xor i1 %call5, true, !dbg !517
  br i1 %Not, label %cold.raise37, label %bb5, !dbg !518, !prof !234

cold.raise37:                                     ; preds = %bb2
  call void @_CNat5ArrayIhE10rangeSliceHRNat5RangeIlEl.cold.raise.1(ptr %this, ptr %range), !dbg !519
  unreachable

bb5:                                              ; preds = %bb2
  %field16 = getelementptr inbounds nuw %"record.std.core:Array<T>", ptr %this, i32 0, i32 0, !dbg !520
  %3 = load ptr addrspace(1), ptr %field16, align 1, !dbg !520
  %field17 = getelementptr inbounds nuw %"record.std.core:Array<T>", ptr %this, i32 0, i32 1, !dbg !521
  %4 = load i64, ptr %field17, align 1, !dbg !521, !range !429
  %add.overflow = call { i64, i1 } @llvm.sadd.with.overflow.i64(i64 %4, i64 %start_), !dbg !521
  %5 = extractvalue { i64, i1 } %add.overflow, 1, !dbg !521
  %6 = call i1 @llvm.expect.i1(i1 %5, i1 false), !dbg !521
  br i1 %6, label %overflow, label %normal, !dbg !521, !prof !234

normal:                                           ; preds = %bb5
  %7 = extractvalue { i64, i1 } %add.overflow, 0, !dbg !521
  %sub.overflow = call { i64, i1 } @llvm.ssub.with.overflow.i64(i64 %end_, i64 %start_), !dbg !522
  %8 = extractvalue { i64, i1 } %sub.overflow, 1, !dbg !522
  %9 = call i1 @llvm.expect.i1(i1 %8, i1 false), !dbg !522
  br i1 %9, label %overflow19, label %normal18, !dbg !522, !prof !234

normal18:                                         ; preds = %normal
  %10 = extractvalue { i64, i1 } %sub.overflow, 0, !dbg !522
  store %"record.std.core:Array<T>" zeroinitializer, ptr %alloca, align 8, !dbg !523
  %store.elem.addr = getelementptr inbounds nuw %"record.std.core:Array<T>", ptr %alloca, i32 0, i32 0, !dbg !523
  store ptr addrspace(1) %3, ptr %store.elem.addr, align 8, !dbg !523
  %store.elem.addr20 = getelementptr inbounds nuw %"record.std.core:Array<T>", ptr %alloca, i32 0, i32 1, !dbg !523
  store i64 %7, ptr %store.elem.addr20, align 8, !dbg !523
  %store.elem.addr21 = getelementptr inbounds nuw %"record.std.core:Array<T>", ptr %alloca, i32 0, i32 2, !dbg !523
  store i64 %10, ptr %store.elem.addr21, align 8, !dbg !523
  %typed.copy.src.field = getelementptr inbounds nuw %"record.std.core:Array<T>", ptr %alloca, i32 0, i32 0, !dbg !523
  %typed.copy.dst.field = getelementptr inbounds nuw %"record.std.core:Array<T>", ptr %1, i32 0, i32 0, !dbg !523
  %typed.copy.leaf = load ptr addrspace(1), ptr %typed.copy.src.field, align 8, !dbg !523
  store ptr addrspace(1) %typed.copy.leaf, ptr %typed.copy.dst.field, align 8, !dbg !523
  %typed.copy.src.field22 = getelementptr inbounds nuw %"record.std.core:Array<T>", ptr %alloca, i32 0, i32 1, !dbg !523
  %typed.copy.dst.field23 = getelementptr inbounds nuw %"record.std.core:Array<T>", ptr %1, i32 0, i32 1, !dbg !523
  %typed.copy.leaf24 = load i64, ptr %typed.copy.src.field22, align 8, !dbg !523
  store i64 %typed.copy.leaf24, ptr %typed.copy.dst.field23, align 8, !dbg !523
  %typed.copy.src.field25 = getelementptr inbounds nuw %"record.std.core:Array<T>", ptr %alloca, i32 0, i32 2, !dbg !523
  %typed.copy.dst.field26 = getelementptr inbounds nuw %"record.std.core:Array<T>", ptr %1, i32 0, i32 2, !dbg !523
  %typed.copy.leaf27 = load i64, ptr %typed.copy.src.field25, align 8, !dbg !523
  store i64 %typed.copy.leaf27, ptr %typed.copy.dst.field26, align 8, !dbg !523
  %typed.copy.src.field28 = getelementptr inbounds nuw %"record.std.core:Array<T>", ptr %1, i32 0, i32 0
  %typed.copy.dst.field29 = getelementptr inbounds nuw %"record.std.core:Array<T>", ptr %0, i32 0, i32 0
  %typed.copy.leaf30 = load ptr addrspace(1), ptr %typed.copy.src.field28, align 8
  store ptr addrspace(1) %typed.copy.leaf30, ptr %typed.copy.dst.field29, align 1
  %typed.copy.src.field31 = getelementptr inbounds nuw %"record.std.core:Array<T>", ptr %1, i32 0, i32 1
  %typed.copy.dst.field32 = getelementptr inbounds nuw %"record.std.core:Array<T>", ptr %0, i32 0, i32 1
  %typed.copy.leaf33 = load i64, ptr %typed.copy.src.field31, align 8
  store i64 %typed.copy.leaf33, ptr %typed.copy.dst.field32, align 1
  %typed.copy.src.field34 = getelementptr inbounds nuw %"record.std.core:Array<T>", ptr %1, i32 0, i32 2
  %typed.copy.dst.field35 = getelementptr inbounds nuw %"record.std.core:Array<T>", ptr %0, i32 0, i32 2
  %typed.copy.leaf36 = load i64, ptr %typed.copy.src.field34, align 8
  store i64 %typed.copy.leaf36, ptr %typed.copy.dst.field35, align 1
  ret void, !dbg !515

overflow19:                                       ; preds = %normal
  call void @"rt$CreateOverflowException_msg.cold.$const_cjstring.7wrqXNUnPzv"(), !dbg !522
  unreachable, !dbg !522

overflow:                                         ; preds = %bb5
  call void @"rt$CreateOverflowException_msg.cold.$const_cjstring.ciQh56PO1Hn"(), !dbg !521
  unreachable, !dbg !521
}

define available_externally void @"_CNatUarray$37arrayInvalidRangeStepExceptionMessageHl"(ptr noalias writable sret(%"record.std.core:String") %0, i64 noundef %rangeStep) #12 gc "cangjie" !dbg !524 !LinkageType !445 {
allocas:
  %call.sret = alloca %Unit.Type, align 8
  %string.literal = alloca %"record.std.core:String", align 8
  call void @llvm.cj.memset.p0(ptr align 8 %string.literal, i8 0, i64 16, i1 false)
  %string.literal2 = alloca %"record.std.core:String", align 8
  call void @llvm.cj.memset.p0(ptr align 8 %string.literal2, i8 0, i64 16, i1 false)
  br label %bb0

bb0:                                              ; preds = %allocas
  %class.alloc = call noalias ptr addrspace(1) @llvm.cj.malloc.object(ptr @"std.core:StringBuilder.ti", i32 32), !dbg !525
  %call = call ptr addrspace(1) @"_CNat13StringBuilder6<init>Hl"(ptr addrspace(1) %class.alloc, i64 45, ptr @"std.core:StringBuilder.ti"), !dbg !525
  %1 = call ptr addrspace(1) @llvm.cj.gcread.static.ref(ptr @.cjstring.backing), !dbg !526
  %2 = getelementptr inbounds nuw %"record.std.core:String", ptr %string.literal, i32 0, i32 0, !dbg !526
  store ptr addrspace(1) %1, ptr %2, align 8, !dbg !526
  %3 = load i32, ptr getelementptr inbounds nuw (%"record.std.core:String", ptr @"$const_cjstring.75WcuTD0aAC", i32 0, i32 1), align 1, !dbg !526
  %4 = getelementptr inbounds nuw %"record.std.core:String", ptr %string.literal, i32 0, i32 1, !dbg !526
  store i32 %3, ptr %4, align 8, !dbg !526
  %5 = getelementptr inbounds nuw %"record.std.core:String", ptr %string.literal, i32 0, i32 2, !dbg !526
  store i32 33, ptr %5, align 4, !dbg !526
  call void @_CNat13StringBuilder6appendHRNat6StringE(ptr noalias writable sret(%Unit.Type) %call.sret, ptr addrspace(1) %call, ptr %string.literal, ptr @"std.core:StringBuilder.ti"), !dbg !526
  call void @_CNat13StringBuilder6appendHl(ptr noalias writable sret(%Unit.Type) %call.sret, ptr addrspace(1) %call, i64 %rangeStep, ptr @"std.core:StringBuilder.ti"), !dbg !527
  %6 = call ptr addrspace(1) @llvm.cj.gcread.static.ref(ptr @.cjstring.backing), !dbg !528
  %7 = getelementptr inbounds nuw %"record.std.core:String", ptr %string.literal2, i32 0, i32 0, !dbg !528
  store ptr addrspace(1) %6, ptr %7, align 8, !dbg !528
  %8 = load i32, ptr getelementptr inbounds nuw (%"record.std.core:String", ptr @"$const_cjstring.eQR+XJ4ePVG", i32 0, i32 1), align 1, !dbg !528
  %9 = getelementptr inbounds nuw %"record.std.core:String", ptr %string.literal2, i32 0, i32 1, !dbg !528
  store i32 %8, ptr %9, align 8, !dbg !528
  %10 = getelementptr inbounds nuw %"record.std.core:String", ptr %string.literal2, i32 0, i32 2, !dbg !528
  store i32 2, ptr %10, align 4, !dbg !528
  call void @_CNat13StringBuilder6appendHRNat6StringE(ptr noalias writable sret(%Unit.Type) %call.sret, ptr addrspace(1) %call, ptr %string.literal2, ptr @"std.core:StringBuilder.ti"), !dbg !528
  call void @_CNat13StringBuilder8toStringHv(ptr noalias writable sret(%"record.std.core:String") %0, ptr addrspace(1) %call, ptr @"std.core:StringBuilder.ti"), !dbg !525
  ret void, !dbg !529
}

define available_externally nonnull align 8 dereferenceable(64) ptr addrspace(1) @"_CNat24IllegalArgumentException6<init>HRNat6StringE"(ptr addrspace(1) noalias nonnull align 8 dereferenceable(64) %this, ptr noalias readonly captures(none) %message, ptr %outerTI) #12 gc "cangjie" !dbg !530 !cj.param.layouts !455 !LinkageType !445 {
allocas:
  br label %bb0

bb0:                                              ; preds = %allocas
  %call = call ptr addrspace(1) @"_CNat9Exception6<init>HRNat6StringE"(ptr addrspace(1) %this, ptr %message, ptr @"std.core:Exception.ti"), !dbg !532
  ret ptr addrspace(1) %call, !dbg !533
}

define internal void @_CNat5ArrayIhE9normalizeHRNat5RangeIlE(ptr noalias writable sret(%"Tuple<Int64,Int64>") %0, ptr noalias readonly captures(none) dereferenceable(24) %this, ptr noalias readonly captures(none) %range, ptr %outerTI) #12 gc "cangjie" personality ptr @"__cj_personality_v0$" !dbg !534 !cj.param.layouts !510 {
allocas:
  %1 = alloca %"Tuple<Int64,Int64>", align 8
  br label %bb0

bb0:                                              ; preds = %allocas
  br label %bb1, !dbg !535

bb1:                                              ; preds = %bb0
  %field = getelementptr inbounds nuw %"record.std.core:Range<Int64>", ptr %range, i32 0, i32 3, !dbg !536
  %2 = load i1, ptr %field, align 1, !dbg !536
  br i1 %2, label %bb3, label %bb4, !dbg !537

bb3:                                              ; preds = %bb1
  %field1 = getelementptr inbounds nuw %"record.std.core:Range<Int64>", ptr %range, i32 0, i32 0, !dbg !538
  %3 = load i64, ptr %field1, align 1, !dbg !538
  br label %bb2, !dbg !535

bb2:                                              ; preds = %bb4, %bb3
  %alloca.0 = phi i64 [ %3, %bb3 ], [ 0, %bb4 ], !dbg !537
  %field4 = getelementptr inbounds nuw %"record.std.core:Range<Int64>", ptr %range, i32 0, i32 4, !dbg !539
  %4 = load i1, ptr %field4, align 1, !dbg !539
  br i1 %4, label %bb6, label %bb7, !dbg !540

bb6:                                              ; preds = %bb2
  %field5 = getelementptr inbounds nuw %"record.std.core:Range<Int64>", ptr %range, i32 0, i32 1, !dbg !541
  %5 = load i64, ptr %field5, align 1, !dbg !541
  br label %bb5, !dbg !535

bb5:                                              ; preds = %bb7, %bb6
  %alloca3.0 = phi i64 [ %5, %bb6 ], [ %11, %bb7 ], !dbg !540
  %field6 = getelementptr inbounds nuw %"record.std.core:Range<Int64>", ptr %range, i32 0, i32 5, !dbg !542
  %6 = load i1, ptr %field6, align 1, !dbg !542
  br i1 %6, label %bb8, label %bb9, !dbg !542

bb8:                                              ; preds = %bb5
  %field8 = getelementptr inbounds nuw %"record.std.core:Range<Int64>", ptr %range, i32 0, i32 4, !dbg !543
  %7 = load i1, ptr %field8, align 1, !dbg !543
  br label %bb10, !dbg !542

bb10:                                             ; preds = %bb9, %bb8
  %alloca7.0 = phi i1 [ %7, %bb8 ], [ false, %bb9 ], !dbg !544
  br i1 %alloca7.0, label %bb12, label %bb11, !dbg !545

bb12:                                             ; preds = %bb10
  %field10 = getelementptr inbounds nuw %"record.std.core:Range<Int64>", ptr %range, i32 0, i32 2, !dbg !546
  %8 = load i64, ptr %field10, align 1, !dbg !546
  %GT = icmp sgt i64 %8, 0, !dbg !546
  br i1 %GT, label %bb14, label %bb15, !dbg !547

bb14:                                             ; preds = %bb12
  br label %bb13, !dbg !535

bb13:                                             ; preds = %bb15, %bb14
  %alloca9.0 = phi i64 [ 1, %bb14 ], [ -1, %bb15 ], !dbg !547
  %Add = add i64 %alloca3.0, %alloca9.0, !dbg !548
  br label %bb11, !dbg !535

bb11:                                             ; preds = %bb13, %bb10
  %end.0 = phi i64 [ %Add, %bb13 ], [ %alloca3.0, %bb10 ]
  %9 = getelementptr inbounds nuw %"Tuple<Int64,Int64>", ptr %1, i32 0, i32 0, !dbg !549
  store i64 %alloca.0, ptr %9, align 8, !dbg !549
  %10 = getelementptr inbounds nuw %"Tuple<Int64,Int64>", ptr %1, i32 0, i32 1, !dbg !549
  store i64 %end.0, ptr %10, align 8, !dbg !549
  call void @llvm.cj.copy.no.ref.struct.i64(ptr %0, ptr %1, i64 16), !AggType !75
  ret void, !dbg !535

bb15:                                             ; preds = %bb12
  br label %bb13, !dbg !535

bb9:                                              ; preds = %bb5
  br label %bb10, !dbg !542

bb7:                                              ; preds = %bb2
  %field11 = getelementptr inbounds nuw %"record.std.core:Array<T>", ptr %this, i32 0, i32 2, !dbg !550
  %11 = load i64, ptr %field11, align 1, !dbg !550, !range !429
  br label %bb5, !dbg !535

bb4:                                              ; preds = %bb1
  br label %bb2, !dbg !535
}

define internal noundef i1 @_CNat5ArrayIhE7isLegalHll(ptr noalias readonly captures(none) dereferenceable(24) %this, i64 noundef %start_, i64 noundef %end_, ptr %outerTI) #12 gc "cangjie" personality ptr @"__cj_personality_v0$" !dbg !551 !cj.param.layouts !552 {
allocas:
  br label %bb0

bb0:                                              ; preds = %allocas
  br label %bb1, !dbg !553

bb1:                                              ; preds = %bb0
  %LE = icmp sle i64 0, %start_, !dbg !554
  br i1 %LE, label %bb2, label %bb3, !dbg !554

bb2:                                              ; preds = %bb1
  %LE2 = icmp sle i64 %start_, %end_, !dbg !555
  br label %bb4, !dbg !554

bb4:                                              ; preds = %bb3, %bb2
  %alloca1.0 = phi i1 [ %LE2, %bb2 ], [ false, %bb3 ], !dbg !556
  br i1 %alloca1.0, label %bb5, label %bb6, !dbg !554

bb5:                                              ; preds = %bb4
  %field = getelementptr inbounds nuw %"record.std.core:Array<T>", ptr %this, i32 0, i32 2, !dbg !557
  %0 = load i64, ptr %field, align 1, !dbg !557, !range !429
  %LE4 = icmp sle i64 %end_, %0, !dbg !558
  br label %bb7, !dbg !554

bb7:                                              ; preds = %bb6, %bb5
  %alloca3.0 = phi i1 [ %LE4, %bb5 ], [ false, %bb6 ], !dbg !556
  ret i1 %alloca3.0, !dbg !553

bb6:                                              ; preds = %bb4
  br label %bb7, !dbg !554

bb3:                                              ; preds = %bb1
  br label %bb4, !dbg !554
}

define available_externally void @"_CNatUarray$37arrayRangeOutOfBoundsExceptionMessageHllllbbb"(ptr noalias writable sret(%"record.std.core:String") %0, i64 noundef %arraySize, i64 noundef %start, i64 noundef %end, i64 noundef %step, i1 noundef %hasStart, i1 noundef %hasEnd, i1 noundef %isClosed) #12 gc "cangjie" !dbg !559 !LinkageType !445 {
allocas:
  %call.sret = alloca %Unit.Type, align 8
  %string.literal = alloca %"record.std.core:String", align 8
  call void @llvm.cj.memset.p0(ptr align 8 %string.literal, i8 0, i64 16, i1 false)
  %call.sret1 = alloca %"record.std.core:String", align 8
  call void @llvm.cj.memset.p0(ptr align 8 %call.sret1, i8 0, i64 16, i1 false)
  %string.literal3 = alloca %"record.std.core:String", align 8
  call void @llvm.cj.memset.p0(ptr align 8 %string.literal3, i8 0, i64 16, i1 false)
  %string.literal6 = alloca %"record.std.core:String", align 8
  call void @llvm.cj.memset.p0(ptr align 8 %string.literal6, i8 0, i64 16, i1 false)
  br label %bb0

bb0:                                              ; preds = %allocas
  %class.alloc = call noalias ptr addrspace(1) @llvm.cj.malloc.object(ptr @"std.core:StringBuilder.ti", i32 32), !dbg !560
  %call = call ptr addrspace(1) @"_CNat13StringBuilder6<init>Hl"(ptr addrspace(1) %class.alloc, i64 97, ptr @"std.core:StringBuilder.ti"), !dbg !560
  %1 = call ptr addrspace(1) @llvm.cj.gcread.static.ref(ptr @.cjstring.backing), !dbg !561
  %2 = getelementptr inbounds nuw %"record.std.core:String", ptr %string.literal, i32 0, i32 0, !dbg !561
  store ptr addrspace(1) %1, ptr %2, align 8, !dbg !561
  %3 = load i32, ptr getelementptr inbounds nuw (%"record.std.core:String", ptr @"$const_cjstring.dC1+0h8dotQ", i32 0, i32 1), align 1, !dbg !561
  %4 = getelementptr inbounds nuw %"record.std.core:String", ptr %string.literal, i32 0, i32 1, !dbg !561
  store i32 %3, ptr %4, align 8, !dbg !561
  %5 = getelementptr inbounds nuw %"record.std.core:String", ptr %string.literal, i32 0, i32 2, !dbg !561
  store i32 31, ptr %5, align 4, !dbg !561
  call void @_CNat13StringBuilder6appendHRNat6StringE(ptr noalias writable sret(%Unit.Type) %call.sret, ptr addrspace(1) %call, ptr %string.literal, ptr @"std.core:StringBuilder.ti"), !dbg !561
  call void @"_CNatUarray$13rangeToStringHllllbbb"(ptr noalias writable sret(%"record.std.core:String") %call.sret1, i64 %arraySize, i64 %start, i64 %end, i64 %step, i1 %hasStart, i1 %hasEnd, i1 %isClosed), !dbg !562
  call void @_CNat13StringBuilder6appendHRNat6StringE(ptr noalias writable sret(%Unit.Type) %call.sret, ptr addrspace(1) %call, ptr %call.sret1, ptr @"std.core:StringBuilder.ti"), !dbg !563
  %6 = call ptr addrspace(1) @llvm.cj.gcread.static.ref(ptr @.cjstring.backing), !dbg !564
  %7 = getelementptr inbounds nuw %"record.std.core:String", ptr %string.literal3, i32 0, i32 0, !dbg !564
  store ptr addrspace(1) %6, ptr %7, align 8, !dbg !564
  %8 = load i32, ptr getelementptr inbounds nuw (%"record.std.core:String", ptr @"$const_cjstring.2SRLaC8vdDF", i32 0, i32 1), align 1, !dbg !564
  %9 = getelementptr inbounds nuw %"record.std.core:String", ptr %string.literal3, i32 0, i32 1, !dbg !564
  store i32 %8, ptr %9, align 8, !dbg !564
  %10 = getelementptr inbounds nuw %"record.std.core:String", ptr %string.literal3, i32 0, i32 2, !dbg !564
  store i32 22, ptr %10, align 4, !dbg !564
  call void @_CNat13StringBuilder6appendHRNat6StringE(ptr noalias writable sret(%Unit.Type) %call.sret, ptr addrspace(1) %call, ptr %string.literal3, ptr @"std.core:StringBuilder.ti"), !dbg !564
  call void @_CNat13StringBuilder6appendHl(ptr noalias writable sret(%Unit.Type) %call.sret, ptr addrspace(1) %call, i64 %arraySize, ptr @"std.core:StringBuilder.ti"), !dbg !565
  %11 = call ptr addrspace(1) @llvm.cj.gcread.static.ref(ptr @.cjstring.backing), !dbg !566
  %12 = getelementptr inbounds nuw %"record.std.core:String", ptr %string.literal6, i32 0, i32 0, !dbg !566
  store ptr addrspace(1) %11, ptr %12, align 8, !dbg !566
  %13 = load i32, ptr getelementptr inbounds nuw (%"record.std.core:String", ptr @"$const_cjstring.eQR+XJ4ePVG", i32 0, i32 1), align 1, !dbg !566
  %14 = getelementptr inbounds nuw %"record.std.core:String", ptr %string.literal6, i32 0, i32 1, !dbg !566
  store i32 %13, ptr %14, align 8, !dbg !566
  %15 = getelementptr inbounds nuw %"record.std.core:String", ptr %string.literal6, i32 0, i32 2, !dbg !566
  store i32 2, ptr %15, align 4, !dbg !566
  call void @_CNat13StringBuilder6appendHRNat6StringE(ptr noalias writable sret(%Unit.Type) %call.sret, ptr addrspace(1) %call, ptr %string.literal6, ptr @"std.core:StringBuilder.ti"), !dbg !566
  call void @_CNat13StringBuilder8toStringHv(ptr noalias writable sret(%"record.std.core:String") %0, ptr addrspace(1) %call, ptr @"std.core:StringBuilder.ti"), !dbg !560
  ret void, !dbg !567
}

; Function Attrs: nocallback nocreateundeforpoison nofree nosync nounwind speculatable willreturn memory(none)
declare { i64, i1 } @llvm.sadd.with.overflow.i64(i64, i64) #22

; Function Attrs: cold minsize noinline noreturn optsize
define internal void @"rt$CreateOverflowException_msg.cold.$const_cjstring.ciQh56PO1Hn"() #15 gc "cangjie" personality ptr @"__cj_personality_v0$" {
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
  call void @llvm.cj.throw.exception(ptr addrspace(1) %exception) #35
  unreachable
}

; Function Attrs: noinline
declare !cj.param.layouts !235 align 8 ptr addrspace(1) @"rt$CreateOverflowException_msg"(ptr readonly captures(none)) #17 gc "cangjie"

; Function Attrs: nocallback nocreateundeforpoison nofree nosync nounwind speculatable willreturn memory(none)
declare { i64, i1 } @llvm.ssub.with.overflow.i64(i64, i64) #22

; Function Attrs: cold minsize noinline noreturn optsize
define internal void @"rt$CreateOverflowException_msg.cold.$const_cjstring.7wrqXNUnPzv"() #15 gc "cangjie" personality ptr @"__cj_personality_v0$" {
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
  call void @llvm.cj.throw.exception(ptr addrspace(1) %exception) #35
  unreachable
}

; Function Attrs: cold minsize noinline noreturn optsize
define internal void @_CNat5ArrayIhE10rangeSliceHRNat5RangeIlEl.cold.raise.0(ptr noalias %0) #15 gc "cangjie" personality ptr @"__cj_personality_v0$" !dbg !568 !cj.param.layouts !569 {
allocas:
  %1 = alloca %"record.std.core:String", align 8
  call void @llvm.cj.memset.p0(ptr align 8 %1, i8 0, i64 16, i1 false)
  br label %bb3

bb3:                                              ; preds = %allocas
  %field1 = getelementptr inbounds nuw %"record.std.core:Range<Int64>", ptr %0, i32 0, i32 2, !dbg !570
  %2 = load i64, ptr %field1, align 1, !dbg !570
  call void @"_CNatUarray$37arrayInvalidRangeStepExceptionMessageHl"(ptr noalias writable sret(%"record.std.core:String") %1, i64 %2), !dbg !570
  %class.alloc = call noalias ptr addrspace(1) @llvm.cj.malloc.object(ptr @"std.core:IllegalArgumentException.ti", i32 56), !dbg !570
  %call = call ptr addrspace(1) @"_CNat24IllegalArgumentException6<init>HRNat6StringE"(ptr addrspace(1) %class.alloc, ptr %1, ptr @"std.core:IllegalArgumentException.ti"), !dbg !570
  call void @llvm.cj.throw.exception(ptr addrspace(1) %call) #35, !dbg !570
  unreachable, !dbg !570
}

; Function Attrs: cold minsize noinline noreturn optsize
define internal void @_CNat5ArrayIhE10rangeSliceHRNat5RangeIlEl.cold.raise.1(ptr noalias %0, ptr noalias %1) #15 gc "cangjie" personality ptr @"__cj_personality_v0$" !dbg !571 !cj.param.layouts !572 {
allocas:
  %2 = alloca %"record.std.core:String", align 8
  call void @llvm.cj.memset.p0(ptr align 8 %2, i8 0, i64 16, i1 false)
  br label %bb6

bb6:                                              ; preds = %allocas
  %field6 = getelementptr inbounds nuw %"record.std.core:Array<T>", ptr %0, i32 0, i32 2, !dbg !573
  %3 = load i64, ptr %field6, align 1, !dbg !573, !range !429
  %field7 = getelementptr inbounds nuw %"record.std.core:Range<Int64>", ptr %1, i32 0, i32 0, !dbg !573
  %4 = load i64, ptr %field7, align 1, !dbg !573
  %field8 = getelementptr inbounds nuw %"record.std.core:Range<Int64>", ptr %1, i32 0, i32 1, !dbg !573
  %5 = load i64, ptr %field8, align 1, !dbg !573
  %field9 = getelementptr inbounds nuw %"record.std.core:Range<Int64>", ptr %1, i32 0, i32 2, !dbg !573
  %6 = load i64, ptr %field9, align 1, !dbg !573
  %field10 = getelementptr inbounds nuw %"record.std.core:Range<Int64>", ptr %1, i32 0, i32 3, !dbg !573
  %7 = load i1, ptr %field10, align 1, !dbg !573
  %field11 = getelementptr inbounds nuw %"record.std.core:Range<Int64>", ptr %1, i32 0, i32 4, !dbg !573
  %8 = load i1, ptr %field11, align 1, !dbg !573
  %field12 = getelementptr inbounds nuw %"record.std.core:Range<Int64>", ptr %1, i32 0, i32 5, !dbg !573
  %9 = load i1, ptr %field12, align 1, !dbg !573
  call void @"_CNatUarray$37arrayRangeOutOfBoundsExceptionMessageHllllbbb"(ptr noalias writable sret(%"record.std.core:String") %2, i64 %3, i64 %4, i64 %5, i64 %6, i1 %7, i1 %8, i1 %9), !dbg !573
  %class.alloc14 = call noalias ptr addrspace(1) @llvm.cj.malloc.object(ptr @"std.core:IndexOutOfBoundsException.ti", i32 56), !dbg !573
  %call15 = call ptr addrspace(1) @"_CNat25IndexOutOfBoundsException6<init>HRNat6StringE"(ptr addrspace(1) %class.alloc14, ptr %2, ptr @"std.core:IndexOutOfBoundsException.ti"), !dbg !573
  call void @llvm.cj.throw.exception(ptr addrspace(1) %call15) #35, !dbg !573
  unreachable, !dbg !573
}

define internal void @"_CNat5ArrayIhE6<init>Hv"(ptr addrspace(1) noalias %this, ptr addrspace(1) %"$BP", ptr %outerTI) #13 gc "cangjie" personality ptr @"__cj_personality_v0$" !dbg !574 {
bb0:
  br label %bb1, !dbg !575

bb1:                                              ; preds = %bb0
  %store.elem.addr = getelementptr inbounds nuw %"record.std.core:Array<T>", ptr addrspace(1) %this, i32 0, i32 1, !dbg !576
  store i64 0, ptr addrspace(1) %store.elem.addr, align 1, !dbg !576
  %rawarray = call noalias ptr addrspace(1) @llvm.cj.malloc.array(ptr @"RawArray<UInt8>.ti", i64 0, i64 1), !dbg !577
  %store.elem.addr1 = getelementptr inbounds nuw %"record.std.core:Array<T>", ptr addrspace(1) %this, i32 0, i32 0, !dbg !578
  call void (ptr addrspace(1), ptr addrspace(1), ptr addrspace(1), ...) @llvm.cj.gcwrite.ref(ptr addrspace(1) %rawarray, ptr addrspace(1) %"$BP", ptr addrspace(1) %store.elem.addr1, i32 1), !dbg !578
  %store.elem.addr2 = getelementptr inbounds nuw %"record.std.core:Array<T>", ptr addrspace(1) %this, i32 0, i32 2, !dbg !579
  store i64 0, ptr addrspace(1) %store.elem.addr2, align 1, !dbg !579
  ret void, !dbg !575
}

; Function Attrs: inlinehint
define internal void @_CNat5ArrayIhE6copyToHRNatY1_IhElll(ptr noalias writable sret(%Unit.Type) %0, ptr noalias readonly captures(none) dereferenceable(24) %this, ptr noalias readonly captures(none) dereferenceable(24) %dst, i64 noundef %srcStart, i64 noundef %dstStart, i64 noundef %copyLen, ptr %outerTI) #14 gc "cangjie" personality ptr @"__cj_personality_v0$" !dbg !580 !cj.param.layouts !581 {
allocas:
  %call.sret = alloca %"record.std.core:String", align 8
  call void @llvm.cj.memset.p0(ptr align 8 %call.sret, i8 0, i64 16, i1 false)
  %call.sret4 = alloca %"record.std.core:String", align 8
  call void @llvm.cj.memset.p0(ptr align 8 %call.sret4, i8 0, i64 16, i1 false)
  %call.sret8 = alloca %"record.std.core:String", align 8
  call void @llvm.cj.memset.p0(ptr align 8 %call.sret8, i8 0, i64 16, i1 false)
  %call.sret14 = alloca %"record.std.core:String", align 8
  call void @llvm.cj.memset.p0(ptr align 8 %call.sret14, i8 0, i64 16, i1 false)
  %call.sret21 = alloca %"record.std.core:String", align 8
  call void @llvm.cj.memset.p0(ptr align 8 %call.sret21, i8 0, i64 16, i1 false)
  br label %bb0

bb0:                                              ; preds = %allocas
  %Equal = icmp eq i64 %copyLen, 0, !dbg !582
  br i1 %Equal, label %bb3, label %bb2, !dbg !583

bb3:                                              ; preds = %bb0
  ret void, !dbg !584

bb2:                                              ; preds = %bb0
  %LT = icmp slt i64 %copyLen, 0, !dbg !585
  br i1 %LT, label %cold.raise, label %bb5, !dbg !586, !prof !234

cold.raise:                                       ; preds = %bb2
  call void @_CNat5ArrayIhE6copyToHRNatY1_IhElll.cold.raise.0(i64 %copyLen), !dbg !587
  unreachable

bb5:                                              ; preds = %bb2
  %LT3 = icmp slt i64 %srcStart, 0, !dbg !588
  br i1 %LT3, label %bb8, label %bb9, !dbg !588

bb8:                                              ; preds = %bb5
  br label %bb10, !dbg !588

bb10:                                             ; preds = %bb9, %bb8
  %alloca.0 = phi i1 [ true, %bb8 ], [ %LT50, %bb9 ], !dbg !589
  br i1 %alloca.0, label %cold.raise51, label %bb11, !dbg !590, !prof !234

cold.raise51:                                     ; preds = %bb10
  call void @_CNat5ArrayIhE6copyToHRNatY1_IhElll.cold.raise.1(i64 %srcStart, i64 %dstStart), !dbg !591
  unreachable

bb11:                                             ; preds = %bb10
  %field = getelementptr inbounds nuw %"record.std.core:Array<T>", ptr %this, i32 0, i32 2, !dbg !592
  %1 = load i64, ptr %field, align 1, !dbg !592, !range !429
  %GE = icmp sge i64 %srcStart, %1, !dbg !593
  br i1 %GE, label %cold.raise52, label %bb01, !dbg !594, !prof !234

cold.raise52:                                     ; preds = %bb11
  call void @_CNat5ArrayIhE6copyToHRNatY1_IhElll.cold.raise.2(ptr %this, i64 %srcStart), !dbg !595
  unreachable

bb01:                                             ; preds = %bb11
  %field11 = getelementptr inbounds nuw %"record.std.core:Array<T>", ptr %dst, i32 0, i32 2, !dbg !596
  %2 = load i64, ptr %field11, align 1, !dbg !596, !range !429
  %GE12 = icmp sge i64 %dstStart, %2, !dbg !597
  br i1 %GE12, label %cold.raise53, label %bb17, !dbg !598, !prof !234

cold.raise53:                                     ; preds = %bb01
  call void @_CNat5ArrayIhE6copyToHRNatY1_IhElll.cold.raise.3(ptr %dst, i64 %dstStart), !dbg !599
  unreachable

bb17:                                             ; preds = %bb01
  %field17 = getelementptr inbounds nuw %"record.std.core:Array<T>", ptr %this, i32 0, i32 2, !dbg !600
  %3 = load i64, ptr %field17, align 1, !dbg !600, !range !429
  %sub.overflow = call { i64, i1 } @llvm.ssub.with.overflow.i64(i64 %3, i64 %srcStart), !dbg !600
  %4 = extractvalue { i64, i1 } %sub.overflow, 1, !dbg !600
  %5 = call i1 @llvm.expect.i1(i1 %4, i1 false), !dbg !600
  br i1 %5, label %overflow, label %normal, !dbg !600, !prof !234

normal:                                           ; preds = %bb17
  %6 = extractvalue { i64, i1 } %sub.overflow, 0, !dbg !600
  %GT = icmp sgt i64 %copyLen, %6, !dbg !601
  br i1 %GT, label %bb20, label %bb02, !dbg !601

overflow:                                         ; preds = %bb17
  call void @"rt$CreateOverflowException_msg.cold.$const_cjstring.7wrqXNUnPzv"(), !dbg !600
  unreachable, !dbg !600

bb20:                                             ; preds = %normal
  br label %bb22, !dbg !601

bb22:                                             ; preds = %normal47, %bb20
  %alloca18.0 = phi i1 [ true, %bb20 ], [ %GT49, %normal47 ], !dbg !602
  br i1 %alloca18.0, label %cold.raise54, label %bb23, !dbg !603, !prof !234

cold.raise54:                                     ; preds = %bb22
  call void @_CNat5ArrayIhE6copyToHRNatY1_IhElll.cold.raise.4(ptr %this, ptr %dst, i64 %copyLen, i64 %srcStart, i64 %dstStart), !dbg !604
  unreachable

bb23:                                             ; preds = %bb22
  %Equal24 = icmp eq i64 %copyLen, 1, !dbg !605
  br i1 %Equal24, label %bb27, label %bb26, !dbg !606

bb27:                                             ; preds = %bb23
  %field25 = getelementptr inbounds nuw %"record.std.core:Array<T>", ptr %dst, i32 0, i32 0, !dbg !607
  %7 = load ptr addrspace(1), ptr %field25, align 1, !dbg !607
  %field26 = getelementptr inbounds nuw %"record.std.core:Array<T>", ptr %dst, i32 0, i32 1, !dbg !608
  %8 = load i64, ptr %field26, align 1, !dbg !608, !range !429
  %add.overflow = call { i64, i1 } @llvm.sadd.with.overflow.i64(i64 %8, i64 %dstStart), !dbg !608
  %9 = extractvalue { i64, i1 } %add.overflow, 1, !dbg !608
  %10 = call i1 @llvm.expect.i1(i1 %9, i1 false), !dbg !608
  br i1 %10, label %overflow28, label %normal27, !dbg !608, !prof !234

normal27:                                         ; preds = %bb27
  %11 = extractvalue { i64, i1 } %add.overflow, 0, !dbg !608
  %field29 = getelementptr inbounds nuw %"record.std.core:Array<T>", ptr %this, i32 0, i32 0, !dbg !609
  %12 = load ptr addrspace(1), ptr %field29, align 1, !dbg !609
  %field30 = getelementptr inbounds nuw %"record.std.core:Array<T>", ptr %this, i32 0, i32 1, !dbg !610
  %13 = load i64, ptr %field30, align 1, !dbg !610, !range !429
  %add.overflow31 = call { i64, i1 } @llvm.sadd.with.overflow.i64(i64 %13, i64 %srcStart), !dbg !610
  %14 = extractvalue { i64, i1 } %add.overflow31, 1, !dbg !610
  %15 = call i1 @llvm.expect.i1(i1 %14, i1 false), !dbg !610
  br i1 %15, label %overflow33, label %normal32, !dbg !610, !prof !234

normal32:                                         ; preds = %normal27
  %16 = extractvalue { i64, i1 } %add.overflow31, 0, !dbg !610
  %17 = getelementptr inbounds ptr, ptr addrspace(1) %12, i32 1, !dbg !611
  %arr.idx.get.gep = getelementptr inbounds %ArrayLayout.UInt8, ptr addrspace(1) %17, i32 0, i32 1, i64 %16, !dbg !611
  %arr.idx.get = load i8, ptr addrspace(1) %arr.idx.get.gep, align 1, !dbg !611
  %18 = getelementptr inbounds ptr, ptr addrspace(1) %7, i32 1, !dbg !612
  %arr.idx.get.gep34 = getelementptr inbounds %ArrayLayout.UInt8, ptr addrspace(1) %18, i32 0, i32 1, i64 %11, !dbg !612
  store i8 %arr.idx.get, ptr addrspace(1) %arr.idx.get.gep34, align 1, !dbg !612
  ret void, !dbg !584

overflow33:                                       ; preds = %normal27
  call void @"rt$CreateOverflowException_msg.cold.$const_cjstring.ciQh56PO1Hn"(), !dbg !610
  unreachable, !dbg !610

overflow28:                                       ; preds = %bb27
  call void @"rt$CreateOverflowException_msg.cold.$const_cjstring.ciQh56PO1Hn"(), !dbg !608
  unreachable, !dbg !608

bb26:                                             ; preds = %bb23
  %field35 = getelementptr inbounds nuw %"record.std.core:Array<T>", ptr %this, i32 0, i32 0, !dbg !613
  %19 = load ptr addrspace(1), ptr %field35, align 1, !dbg !613
  %field36 = getelementptr inbounds nuw %"record.std.core:Array<T>", ptr %dst, i32 0, i32 0, !dbg !614
  %20 = load ptr addrspace(1), ptr %field36, align 1, !dbg !614
  %field37 = getelementptr inbounds nuw %"record.std.core:Array<T>", ptr %this, i32 0, i32 1, !dbg !615
  %21 = load i64, ptr %field37, align 1, !dbg !615, !range !429
  %add.overflow38 = call { i64, i1 } @llvm.sadd.with.overflow.i64(i64 %21, i64 %srcStart), !dbg !615
  %22 = extractvalue { i64, i1 } %add.overflow38, 1, !dbg !615
  %23 = call i1 @llvm.expect.i1(i1 %22, i1 false), !dbg !615
  br i1 %23, label %overflow40, label %normal39, !dbg !615, !prof !234

normal39:                                         ; preds = %bb26
  %24 = extractvalue { i64, i1 } %add.overflow38, 0, !dbg !615
  %field41 = getelementptr inbounds nuw %"record.std.core:Array<T>", ptr %dst, i32 0, i32 1, !dbg !616
  %25 = load i64, ptr %field41, align 1, !dbg !616, !range !429
  %add.overflow42 = call { i64, i1 } @llvm.sadd.with.overflow.i64(i64 %25, i64 %dstStart), !dbg !616
  %26 = extractvalue { i64, i1 } %add.overflow42, 1, !dbg !616
  %27 = call i1 @llvm.expect.i1(i1 %26, i1 false), !dbg !616
  br i1 %27, label %overflow44, label %normal43, !dbg !616, !prof !234

normal43:                                         ; preds = %normal39
  %28 = extractvalue { i64, i1 } %add.overflow42, 0, !dbg !616
  %arr.data.len = mul i64 %copyLen, 1, !dbg !617
  %29 = getelementptr ptr, ptr addrspace(1) %19, i32 1, !dbg !617
  %src.arr.data = getelementptr inbounds nuw %ArrayLayout.UInt8, ptr addrspace(1) %29, i32 0, i32 1, !dbg !617
  %30 = getelementptr ptr, ptr addrspace(1) %20, i32 1, !dbg !617
  %dst.arr.data = getelementptr inbounds nuw %ArrayLayout.UInt8, ptr addrspace(1) %30, i32 0, i32 1, !dbg !617
  %src.arr.elem = getelementptr inbounds i8, ptr addrspace(1) %src.arr.data, i64 %24, !dbg !617
  %dst.arr.elem = getelementptr inbounds i8, ptr addrspace(1) %dst.arr.data, i64 %28, !dbg !617
  call void @llvm.memmove.p1.p1.i64(ptr addrspace(1) align 1 %dst.arr.elem, ptr addrspace(1) align 1 %src.arr.elem, i64 %arr.data.len, i1 false), !dbg !617
  ret void, !dbg !584

overflow44:                                       ; preds = %normal39
  call void @"rt$CreateOverflowException_msg.cold.$const_cjstring.ciQh56PO1Hn"(), !dbg !616
  unreachable, !dbg !616

overflow40:                                       ; preds = %bb26
  call void @"rt$CreateOverflowException_msg.cold.$const_cjstring.ciQh56PO1Hn"(), !dbg !615
  unreachable, !dbg !615

bb02:                                             ; preds = %normal
  %field45 = getelementptr inbounds nuw %"record.std.core:Array<T>", ptr %dst, i32 0, i32 2, !dbg !618
  %31 = load i64, ptr %field45, align 1, !dbg !618, !range !429
  %sub.overflow46 = call { i64, i1 } @llvm.ssub.with.overflow.i64(i64 %31, i64 %dstStart), !dbg !618
  %32 = extractvalue { i64, i1 } %sub.overflow46, 1, !dbg !618
  %33 = call i1 @llvm.expect.i1(i1 %32, i1 false), !dbg !618
  br i1 %33, label %overflow48, label %normal47, !dbg !618, !prof !234

normal47:                                         ; preds = %bb02
  %34 = extractvalue { i64, i1 } %sub.overflow46, 0, !dbg !618
  %GT49 = icmp sgt i64 %copyLen, %34, !dbg !619
  br label %bb22, !dbg !619

overflow48:                                       ; preds = %bb02
  call void @"rt$CreateOverflowException_msg.cold.$const_cjstring.7wrqXNUnPzv"(), !dbg !618
  unreachable, !dbg !618

bb9:                                              ; preds = %bb5
  %LT50 = icmp slt i64 %dstStart, 0, !dbg !620
  br label %bb10, !dbg !620
}

declare void @"_CNatUarray$38arrayCopyInvalidLengthExceptionMessageHl"(ptr noalias writable sret(%"record.std.core:String"), i64 noundef) #12 gc "cangjie"

declare void @"_CNatUarray$38arrayCopyNegativeIndexExceptionMessageHll"(ptr noalias writable sret(%"record.std.core:String"), i64 noundef, i64 noundef) #12 gc "cangjie"

declare void @"_CNatUarray$36arrayCopySourceIndexExceptionMessageHll"(ptr noalias writable sret(%"record.std.core:String"), i64 noundef, i64 noundef) #12 gc "cangjie"

define internal noundef i64 @_CNatXRNat5ArrayIhE4sizepgHv(ptr noalias readonly captures(none) dereferenceable(24) %this, ptr %outerTI) #12 gc "cangjie" personality ptr @"__cj_personality_v0$" !dbg !621 !cj.param.layouts !552 {
allocas:
  br label %bb0

bb0:                                              ; preds = %allocas
  %field = getelementptr inbounds nuw %"record.std.core:Array<T>", ptr %this, i32 0, i32 2, !dbg !622
  %0 = load i64, ptr %field, align 1, !dbg !622, !range !429
  ret i64 %0, !dbg !623
}

declare void @"_CNatUarray$41arrayCopyDestinationIndexExceptionMessageHll"(ptr noalias writable sret(%"record.std.core:String"), i64 noundef, i64 noundef) #12 gc "cangjie"

declare void @"_CNatUarray$42arrayCopyLengthOutOfBoundsExceptionMessageHlllll"(ptr noalias writable sret(%"record.std.core:String"), i64 noundef, i64 noundef, i64 noundef, i64 noundef, i64 noundef) #12 gc "cangjie"

; Function Attrs: nocallback nofree nosync nounwind willreturn memory(argmem: readwrite)
declare void @llvm.memmove.p1.p1.i64(ptr addrspace(1) writeonly captures(none), ptr addrspace(1) readonly captures(none), i64, i1 immarg) #23

; Function Attrs: cold minsize noinline noreturn optsize
define internal void @_CNat5ArrayIhE6copyToHRNatY1_IhElll.cold.raise.0(i64 %0) #15 gc "cangjie" personality ptr @"__cj_personality_v0$" !dbg !624 {
allocas:
  %1 = alloca %"record.std.core:String", align 8
  call void @llvm.cj.memset.p0(ptr align 8 %1, i8 0, i64 16, i1 false)
  br label %bb6

bb6:                                              ; preds = %allocas
  call void @"_CNatUarray$38arrayCopyInvalidLengthExceptionMessageHl"(ptr noalias writable sret(%"record.std.core:String") %1, i64 %0), !dbg !625
  %class.alloc = call noalias ptr addrspace(1) @llvm.cj.malloc.object(ptr @"std.core:IllegalArgumentException.ti", i32 56), !dbg !625
  %call = call ptr addrspace(1) @"_CNat24IllegalArgumentException6<init>HRNat6StringE"(ptr addrspace(1) %class.alloc, ptr %1, ptr @"std.core:IllegalArgumentException.ti"), !dbg !625
  call void @llvm.cj.throw.exception(ptr addrspace(1) %call) #35, !dbg !625
  unreachable, !dbg !625
}

; Function Attrs: cold minsize noinline noreturn optsize
define internal void @_CNat5ArrayIhE6copyToHRNatY1_IhElll.cold.raise.1(i64 %0, i64 %1) #15 gc "cangjie" personality ptr @"__cj_personality_v0$" !dbg !626 {
allocas:
  %2 = alloca %"record.std.core:String", align 8
  call void @llvm.cj.memset.p0(ptr align 8 %2, i8 0, i64 16, i1 false)
  br label %bb12

bb12:                                             ; preds = %allocas
  call void @"_CNatUarray$38arrayCopyNegativeIndexExceptionMessageHll"(ptr noalias writable sret(%"record.std.core:String") %2, i64 %0, i64 %1), !dbg !627
  %class.alloc5 = call noalias ptr addrspace(1) @llvm.cj.malloc.object(ptr @"std.core:IndexOutOfBoundsException.ti", i32 56), !dbg !627
  %call6 = call ptr addrspace(1) @"_CNat25IndexOutOfBoundsException6<init>HRNat6StringE"(ptr addrspace(1) %class.alloc5, ptr %2, ptr @"std.core:IndexOutOfBoundsException.ti"), !dbg !627
  call void @llvm.cj.throw.exception(ptr addrspace(1) %call6) #35, !dbg !627
  unreachable, !dbg !627
}

; Function Attrs: cold minsize noinline noreturn optsize
define internal void @_CNat5ArrayIhE6copyToHRNatY1_IhElll.cold.raise.2(ptr noalias %0, i64 %1) #15 gc "cangjie" personality ptr @"__cj_personality_v0$" !dbg !628 !cj.param.layouts !552 {
allocas:
  %2 = alloca %"record.std.core:String", align 8
  call void @llvm.cj.memset.p0(ptr align 8 %2, i8 0, i64 16, i1 false)
  br label %bb15

bb15:                                             ; preds = %allocas
  %field7 = getelementptr inbounds nuw %"record.std.core:Array<T>", ptr %0, i32 0, i32 2, !dbg !629
  %3 = load i64, ptr %field7, align 1, !dbg !629, !range !429
  call void @"_CNatUarray$36arrayCopySourceIndexExceptionMessageHll"(ptr noalias writable sret(%"record.std.core:String") %2, i64 %1, i64 %3), !dbg !629
  %class.alloc9 = call noalias ptr addrspace(1) @llvm.cj.malloc.object(ptr @"std.core:IndexOutOfBoundsException.ti", i32 56), !dbg !629
  %call10 = call ptr addrspace(1) @"_CNat25IndexOutOfBoundsException6<init>HRNat6StringE"(ptr addrspace(1) %class.alloc9, ptr %2, ptr @"std.core:IndexOutOfBoundsException.ti"), !dbg !629
  call void @llvm.cj.throw.exception(ptr addrspace(1) %call10) #35, !dbg !629
  unreachable, !dbg !629
}

; Function Attrs: cold minsize noinline noreturn optsize
define internal void @_CNat5ArrayIhE6copyToHRNatY1_IhElll.cold.raise.3(ptr noalias %0, i64 %1) #15 gc "cangjie" personality ptr @"__cj_personality_v0$" !dbg !630 !cj.param.layouts !552 {
allocas:
  %2 = alloca %"record.std.core:String", align 8
  call void @llvm.cj.memset.p0(ptr align 8 %2, i8 0, i64 16, i1 false)
  br label %bb18

bb18:                                             ; preds = %allocas
  %call13 = call i64 @_CNatXRNat5ArrayIhE4sizepgHv(ptr %0, ptr @"std.core:Array<UInt8>.ti"), !dbg !631
  call void @"_CNatUarray$41arrayCopyDestinationIndexExceptionMessageHll"(ptr noalias writable sret(%"record.std.core:String") %2, i64 %1, i64 %call13), !dbg !631
  %class.alloc15 = call noalias ptr addrspace(1) @llvm.cj.malloc.object(ptr @"std.core:IndexOutOfBoundsException.ti", i32 56), !dbg !631
  %call16 = call ptr addrspace(1) @"_CNat25IndexOutOfBoundsException6<init>HRNat6StringE"(ptr addrspace(1) %class.alloc15, ptr %2, ptr @"std.core:IndexOutOfBoundsException.ti"), !dbg !631
  call void @llvm.cj.throw.exception(ptr addrspace(1) %call16) #35, !dbg !631
  unreachable, !dbg !631
}

; Function Attrs: cold minsize noinline noreturn optsize
define internal void @_CNat5ArrayIhE6copyToHRNatY1_IhElll.cold.raise.4(ptr noalias %0, ptr noalias %1, i64 %2, i64 %3, i64 %4) #15 gc "cangjie" personality ptr @"__cj_personality_v0$" !dbg !632 !cj.param.layouts !633 {
allocas:
  %5 = alloca %"record.std.core:String", align 8
  call void @llvm.cj.memset.p0(ptr align 8 %5, i8 0, i64 16, i1 false)
  br label %bb24

bb24:                                             ; preds = %allocas
  %field19 = getelementptr inbounds nuw %"record.std.core:Array<T>", ptr %0, i32 0, i32 2, !dbg !634
  %6 = load i64, ptr %field19, align 1, !dbg !634, !range !429
  %call20 = call i64 @_CNatXRNat5ArrayIhE4sizepgHv(ptr %1, ptr @"std.core:Array<UInt8>.ti"), !dbg !634
  call void @"_CNatUarray$42arrayCopyLengthOutOfBoundsExceptionMessageHlllll"(ptr noalias writable sret(%"record.std.core:String") %5, i64 %2, i64 %6, i64 %3, i64 %call20, i64 %4), !dbg !634
  %class.alloc22 = call noalias ptr addrspace(1) @llvm.cj.malloc.object(ptr @"std.core:IndexOutOfBoundsException.ti", i32 56), !dbg !634
  %call23 = call ptr addrspace(1) @"_CNat25IndexOutOfBoundsException6<init>HRNat6StringE"(ptr addrspace(1) %class.alloc22, ptr %5, ptr @"std.core:IndexOutOfBoundsException.ti"), !dbg !634
  call void @llvm.cj.throw.exception(ptr addrspace(1) %call23) #35, !dbg !634
  unreachable, !dbg !634
}

define internal void @"_CNat5ArrayIlE6<init>Hv"(ptr addrspace(1) noalias %this, ptr addrspace(1) %"$BP", ptr %outerTI) #13 gc "cangjie" personality ptr @"__cj_personality_v0$" !dbg !635 {
bb0:
  br label %bb1, !dbg !636

bb1:                                              ; preds = %bb0
  %store.elem.addr = getelementptr inbounds nuw %"record.std.core:Array<T>", ptr addrspace(1) %this, i32 0, i32 1, !dbg !637
  store i64 0, ptr addrspace(1) %store.elem.addr, align 1, !dbg !637
  %rawarray = call noalias ptr addrspace(1) @llvm.cj.malloc.array(ptr @"RawArray<Int64>.ti", i64 0, i64 8), !dbg !638
  %store.elem.addr1 = getelementptr inbounds nuw %"record.std.core:Array<T>", ptr addrspace(1) %this, i32 0, i32 0, !dbg !639
  call void (ptr addrspace(1), ptr addrspace(1), ptr addrspace(1), ...) @llvm.cj.gcwrite.ref(ptr addrspace(1) %rawarray, ptr addrspace(1) %"$BP", ptr addrspace(1) %store.elem.addr1, i32 1), !dbg !639
  %store.elem.addr2 = getelementptr inbounds nuw %"record.std.core:Array<T>", ptr addrspace(1) %this, i32 0, i32 2, !dbg !640
  store i64 0, ptr addrspace(1) %store.elem.addr2, align 1, !dbg !640
  ret void, !dbg !636
}

; Function Attrs: inlinehint
define internal void @"_CNat5RangeIlE6<init>Hlllbbb$withoutTI"(ptr addrspace(1) noalias %this, ptr addrspace(1) %"$BP", i64 noundef %start, i64 noundef %end, i64 noundef %step, i1 noundef %hasStart, i1 noundef %hasEnd, i1 noundef %isClosed, ptr %outerTI) #24 gc "cangjie" personality ptr @"__cj_personality_v0$" !dbg !641 {
allocas:
  %string.literal = alloca %"record.std.core:String", align 8
  call void @llvm.cj.memset.p0(ptr align 8 %string.literal, i8 0, i64 16, i1 false)
  br label %bb0

bb0:                                              ; preds = %allocas
  br label %bb1, !dbg !642

bb1:                                              ; preds = %bb0
  %Equal = icmp eq i64 %step, 0, !dbg !643
  br i1 %Equal, label %cold.raise, label %bb2, !dbg !644, !prof !234

cold.raise:                                       ; preds = %bb1
  call void @"_CNat5RangeIlE6<init>Hlllbbb$withoutTI.cold.raise.0"(), !dbg !645
  unreachable

bb2:                                              ; preds = %bb1
  %store.elem.addr = getelementptr inbounds nuw %"record.std.core:Range<Int64>", ptr addrspace(1) %this, i32 0, i32 0, !dbg !646
  store i64 %start, ptr addrspace(1) %store.elem.addr, align 1, !dbg !646
  %store.elem.addr1 = getelementptr inbounds nuw %"record.std.core:Range<Int64>", ptr addrspace(1) %this, i32 0, i32 1, !dbg !647
  store i64 %end, ptr addrspace(1) %store.elem.addr1, align 1, !dbg !647
  %store.elem.addr2 = getelementptr inbounds nuw %"record.std.core:Range<Int64>", ptr addrspace(1) %this, i32 0, i32 2, !dbg !648
  store i64 %step, ptr addrspace(1) %store.elem.addr2, align 1, !dbg !648
  %store.elem.addr3 = getelementptr inbounds nuw %"record.std.core:Range<Int64>", ptr addrspace(1) %this, i32 0, i32 3, !dbg !649
  store i1 %hasStart, ptr addrspace(1) %store.elem.addr3, align 1, !dbg !649
  %store.elem.addr4 = getelementptr inbounds nuw %"record.std.core:Range<Int64>", ptr addrspace(1) %this, i32 0, i32 4, !dbg !650
  store i1 %hasEnd, ptr addrspace(1) %store.elem.addr4, align 1, !dbg !650
  %store.elem.addr5 = getelementptr inbounds nuw %"record.std.core:Range<Int64>", ptr addrspace(1) %this, i32 0, i32 5, !dbg !651
  store i1 %isClosed, ptr addrspace(1) %store.elem.addr5, align 1, !dbg !651
  ret void, !dbg !642
}

define internal void @"_CNat5RangeIlE6<init>Hlllbbb"(ptr addrspace(1) %this.withTI, i64 %0, i64 %1, i64 %2, i1 %3, i1 %4, i1 %5, ptr %6) #12 gc "cangjie" personality ptr @"__cj_personality_v0$" {
entry:
  %7 = getelementptr ptr, ptr addrspace(1) %this.withTI, i32 1
  call void @"_CNat5RangeIlE6<init>Hlllbbb$withoutTI"(ptr addrspace(1) %7, ptr addrspace(1) %this.withTI, i64 %0, i64 %1, i64 %2, i1 %3, i1 %4, i1 %5, ptr %6)
  ret void
}

; Function Attrs: cold minsize noinline noreturn optsize
define internal void @"_CNat5RangeIlE6<init>Hlllbbb$withoutTI.cold.raise.0"() #15 gc "cangjie" personality ptr @"__cj_personality_v0$" !dbg !652 {
allocas:
  %0 = alloca %"record.std.core:String", align 8
  call void @llvm.cj.memset.p0(ptr align 8 %0, i8 0, i64 16, i1 false)
  br label %bb3

bb3:                                              ; preds = %allocas
  %1 = call ptr addrspace(1) @llvm.cj.gcread.static.ref(ptr @.cjstring.backing), !dbg !653
  %2 = getelementptr inbounds nuw %"record.std.core:String", ptr %0, i32 0, i32 0, !dbg !653
  store ptr addrspace(1) %1, ptr %2, align 8, !dbg !653
  %3 = load i32, ptr getelementptr inbounds nuw (%"record.std.core:String", ptr @"$const_cjstring.6L74QkhzLlH", i32 0, i32 1), align 1, !dbg !653
  %4 = getelementptr inbounds nuw %"record.std.core:String", ptr %0, i32 0, i32 1, !dbg !653
  store i32 %3, ptr %4, align 8, !dbg !653
  %5 = getelementptr inbounds nuw %"record.std.core:String", ptr %0, i32 0, i32 2, !dbg !653
  store i32 42, ptr %5, align 4, !dbg !653
  %class.alloc = call noalias ptr addrspace(1) @llvm.cj.malloc.object(ptr @"std.core:IllegalArgumentException.ti", i32 56), !dbg !653
  %call = call ptr addrspace(1) @"_CNat24IllegalArgumentException6<init>HRNat6StringE"(ptr addrspace(1) %class.alloc, ptr %0, ptr @"std.core:IllegalArgumentException.ti"), !dbg !653
  call void @llvm.cj.throw.exception(ptr addrspace(1) %call) #35, !dbg !653
  unreachable, !dbg !653
}

define internal noundef i1 @"_CNat5RangeIlE7isEmptyHv$withoutTI"(ptr noalias readonly captures(none) %this, ptr %outerTI) #25 gc "cangjie" personality ptr @"__cj_personality_v0$" !dbg !654 !cj.param.layouts !569 {
allocas:
  br label %bb0

bb0:                                              ; preds = %allocas
  br label %bb1, !dbg !655

bb1:                                              ; preds = %bb0
  %field = getelementptr inbounds nuw %"record.std.core:Range<Int64>", ptr %this, i32 0, i32 5, !dbg !656
  %0 = load i1, ptr %field, align 1, !dbg !656
  br i1 %0, label %bb3, label %bb8, !dbg !657

bb3:                                              ; preds = %bb1
  %field1 = getelementptr inbounds nuw %"record.std.core:Range<Int64>", ptr %this, i32 0, i32 2, !dbg !658
  %1 = load i64, ptr %field1, align 1, !dbg !658
  %GT = icmp sgt i64 %1, 0, !dbg !658
  br i1 %GT, label %bb5, label %bb4, !dbg !659

bb5:                                              ; preds = %bb3
  %field2 = getelementptr inbounds nuw %"record.std.core:Range<Int64>", ptr %this, i32 0, i32 0, !dbg !660
  %2 = load i64, ptr %field2, align 1, !dbg !660
  %field3 = getelementptr inbounds nuw %"record.std.core:Range<Int64>", ptr %this, i32 0, i32 1, !dbg !661
  %3 = load i64, ptr %field3, align 1, !dbg !661
  %GT4 = icmp sgt i64 %2, %3, !dbg !660
  ret i1 %GT4, !dbg !655

bb4:                                              ; preds = %bb3
  %field5 = getelementptr inbounds nuw %"record.std.core:Range<Int64>", ptr %this, i32 0, i32 0, !dbg !662
  %4 = load i64, ptr %field5, align 1, !dbg !662
  %field6 = getelementptr inbounds nuw %"record.std.core:Range<Int64>", ptr %this, i32 0, i32 1, !dbg !663
  %5 = load i64, ptr %field6, align 1, !dbg !663
  %LT = icmp slt i64 %4, %5, !dbg !662
  ret i1 %LT, !dbg !655

bb8:                                              ; preds = %bb1
  %field7 = getelementptr inbounds nuw %"record.std.core:Range<Int64>", ptr %this, i32 0, i32 2, !dbg !664
  %6 = load i64, ptr %field7, align 1, !dbg !664
  %GT8 = icmp sgt i64 %6, 0, !dbg !664
  br i1 %GT8, label %bb10, label %bb9, !dbg !665

bb10:                                             ; preds = %bb8
  %field9 = getelementptr inbounds nuw %"record.std.core:Range<Int64>", ptr %this, i32 0, i32 0, !dbg !666
  %7 = load i64, ptr %field9, align 1, !dbg !666
  %field10 = getelementptr inbounds nuw %"record.std.core:Range<Int64>", ptr %this, i32 0, i32 1, !dbg !667
  %8 = load i64, ptr %field10, align 1, !dbg !667
  %GE = icmp sge i64 %7, %8, !dbg !666
  ret i1 %GE, !dbg !655

bb9:                                              ; preds = %bb8
  %field11 = getelementptr inbounds nuw %"record.std.core:Range<Int64>", ptr %this, i32 0, i32 0, !dbg !668
  %9 = load i64, ptr %field11, align 1, !dbg !668
  %field12 = getelementptr inbounds nuw %"record.std.core:Range<Int64>", ptr %this, i32 0, i32 1, !dbg !669
  %10 = load i64, ptr %field12, align 1, !dbg !669
  %LE = icmp sle i64 %9, %10, !dbg !668
  ret i1 %LE, !dbg !655
}

define internal noundef i1 @_CNat5RangeIlE7isEmptyHv(ptr addrspace(1) noalias readonly captures(none) %this, ptr %outerTI) #26 gc "cangjie" personality ptr @"__cj_personality_v0$" {
allocas:
  br label %bb0

bb0:                                              ; preds = %allocas
  br label %bb1

bb1:                                              ; preds = %bb0
  %field = getelementptr inbounds nuw %"record.std.core:Range<Int64>", ptr addrspace(1) %this, i32 0, i32 5
  %0 = load i1, ptr addrspace(1) %field, align 1
  br i1 %0, label %bb3, label %bb8

bb3:                                              ; preds = %bb1
  %field1 = getelementptr inbounds nuw %"record.std.core:Range<Int64>", ptr addrspace(1) %this, i32 0, i32 2
  %1 = load i64, ptr addrspace(1) %field1, align 1
  %GT = icmp sgt i64 %1, 0
  br i1 %GT, label %bb5, label %bb4

bb5:                                              ; preds = %bb3
  %field2 = getelementptr inbounds nuw %"record.std.core:Range<Int64>", ptr addrspace(1) %this, i32 0, i32 0
  %2 = load i64, ptr addrspace(1) %field2, align 1
  %field3 = getelementptr inbounds nuw %"record.std.core:Range<Int64>", ptr addrspace(1) %this, i32 0, i32 1
  %3 = load i64, ptr addrspace(1) %field3, align 1
  %GT4 = icmp sgt i64 %2, %3
  ret i1 %GT4

bb4:                                              ; preds = %bb3
  %field5 = getelementptr inbounds nuw %"record.std.core:Range<Int64>", ptr addrspace(1) %this, i32 0, i32 0
  %4 = load i64, ptr addrspace(1) %field5, align 1
  %field6 = getelementptr inbounds nuw %"record.std.core:Range<Int64>", ptr addrspace(1) %this, i32 0, i32 1
  %5 = load i64, ptr addrspace(1) %field6, align 1
  %LT = icmp slt i64 %4, %5
  ret i1 %LT

bb8:                                              ; preds = %bb1
  %field7 = getelementptr inbounds nuw %"record.std.core:Range<Int64>", ptr addrspace(1) %this, i32 0, i32 2
  %6 = load i64, ptr addrspace(1) %field7, align 1
  %GT8 = icmp sgt i64 %6, 0
  br i1 %GT8, label %bb10, label %bb9

bb10:                                             ; preds = %bb8
  %field9 = getelementptr inbounds nuw %"record.std.core:Range<Int64>", ptr addrspace(1) %this, i32 0, i32 0
  %7 = load i64, ptr addrspace(1) %field9, align 1
  %field10 = getelementptr inbounds nuw %"record.std.core:Range<Int64>", ptr addrspace(1) %this, i32 0, i32 1
  %8 = load i64, ptr addrspace(1) %field10, align 1
  %GE = icmp sge i64 %7, %8
  ret i1 %GE

bb9:                                              ; preds = %bb8
  %field11 = getelementptr inbounds nuw %"record.std.core:Range<Int64>", ptr addrspace(1) %this, i32 0, i32 0
  %9 = load i64, ptr addrspace(1) %field11, align 1
  %field12 = getelementptr inbounds nuw %"record.std.core:Range<Int64>", ptr addrspace(1) %this, i32 0, i32 1
  %10 = load i64, ptr addrspace(1) %field12, align 1
  %LE = icmp sle i64 %9, %10
  ret i1 %LE
}

define internal align 8 ptr addrspace(1) @"_CNat8IteratorICNat17StackTraceElementEE6<init>Hv"(ptr addrspace(1) noalias nonnull align 8 dereferenceable(8) %this, ptr %outerTI) #12 gc "cangjie" personality ptr @"__cj_personality_v0$" !dbg !670 {
allocas:
  br label %bb0

bb0:                                              ; preds = %allocas
  br label %bb01, !dbg !672

bb01:                                             ; preds = %bb0
  br label %bb1, !dbg !672

bb1:                                              ; preds = %bb01
  %ti = load ptr, ptr addrspace(1) %this, align 8, !dbg !672, !invariant.load !7
  %finalizer.flags.addr = getelementptr inbounds nuw %TypeInfo, ptr %ti, i32 0, i32 2, !dbg !672
  %finalizer.flags = load i8, ptr %finalizer.flags.addr, align 1, !dbg !672
  %0 = and i8 %finalizer.flags, 2, !dbg !672
  %finalizer.required = icmp ne i8 %0, 0, !dbg !672
  br i1 %finalizer.required, label %finalizer.register, label %finalizer.return, !dbg !672

finalizer.return:                                 ; preds = %finalizer.register, %bb1
  %finalizer.receiver = phi ptr addrspace(1) [ %this, %bb1 ], [ %1, %finalizer.register ], !dbg !672
  ret ptr addrspace(1) %finalizer.receiver, !dbg !673

finalizer.register:                               ; preds = %bb1
  %1 = call ptr addrspace(1) @CJ_MCC_OnFinalizerCreated(ptr addrspace(1) %this), !dbg !672
  br label %finalizer.return, !dbg !672
}

declare ptr addrspace(1) @CJ_MCC_OnFinalizerCreated(ptr addrspace(1)) #27

define internal align 8 ptr addrspace(1) @"_CNat8IteratorIhE6<init>Hv"(ptr addrspace(1) noalias nonnull align 8 dereferenceable(8) %this, ptr %outerTI) #12 gc "cangjie" personality ptr @"__cj_personality_v0$" !dbg !674 {
allocas:
  br label %bb0

bb0:                                              ; preds = %allocas
  br label %bb01, !dbg !675

bb01:                                             ; preds = %bb0
  br label %bb1, !dbg !675

bb1:                                              ; preds = %bb01
  %ti = load ptr, ptr addrspace(1) %this, align 8, !dbg !675, !invariant.load !7
  %finalizer.flags.addr = getelementptr inbounds nuw %TypeInfo, ptr %ti, i32 0, i32 2, !dbg !675
  %finalizer.flags = load i8, ptr %finalizer.flags.addr, align 1, !dbg !675
  %0 = and i8 %finalizer.flags, 2, !dbg !675
  %finalizer.required = icmp ne i8 %0, 0, !dbg !675
  br i1 %finalizer.required, label %finalizer.register, label %finalizer.return, !dbg !675

finalizer.return:                                 ; preds = %finalizer.register, %bb1
  %finalizer.receiver = phi ptr addrspace(1) [ %this, %bb1 ], [ %1, %finalizer.register ], !dbg !675
  ret ptr addrspace(1) %finalizer.receiver, !dbg !676

finalizer.register:                               ; preds = %bb1
  %1 = call ptr addrspace(1) @CJ_MCC_OnFinalizerCreated(ptr addrspace(1) %this), !dbg !675
  br label %finalizer.return, !dbg !675
}

define internal align 8 ptr addrspace(1) @"_CNat8IteratorIlE6<init>Hv"(ptr addrspace(1) noalias nonnull align 8 dereferenceable(8) %this, ptr %outerTI) #12 gc "cangjie" personality ptr @"__cj_personality_v0$" !dbg !677 {
allocas:
  br label %bb0

bb0:                                              ; preds = %allocas
  br label %bb01, !dbg !678

bb01:                                             ; preds = %bb0
  br label %bb1, !dbg !678

bb1:                                              ; preds = %bb01
  %ti = load ptr, ptr addrspace(1) %this, align 8, !dbg !678, !invariant.load !7
  %finalizer.flags.addr = getelementptr inbounds nuw %TypeInfo, ptr %ti, i32 0, i32 2, !dbg !678
  %finalizer.flags = load i8, ptr %finalizer.flags.addr, align 1, !dbg !678
  %0 = and i8 %finalizer.flags, 2, !dbg !678
  %finalizer.required = icmp ne i8 %0, 0, !dbg !678
  br i1 %finalizer.required, label %finalizer.register, label %finalizer.return, !dbg !678

finalizer.return:                                 ; preds = %finalizer.register, %bb1
  %finalizer.receiver = phi ptr addrspace(1) [ %this, %bb1 ], [ %1, %finalizer.register ], !dbg !678
  ret ptr addrspace(1) %finalizer.receiver, !dbg !679

finalizer.register:                               ; preds = %bb1
  %1 = call ptr addrspace(1) @CJ_MCC_OnFinalizerCreated(ptr addrspace(1) %this), !dbg !678
  br label %finalizer.return, !dbg !678
}

define internal noundef i64 @_CNatXRNat5ArrayIlE4sizepgHv(ptr noalias readonly captures(none) dereferenceable(24) %this, ptr %outerTI) #12 gc "cangjie" personality ptr @"__cj_personality_v0$" !dbg !680 !cj.param.layouts !552 {
allocas:
  br label %bb0

bb0:                                              ; preds = %allocas
  %field = getelementptr inbounds nuw %"record.std.core:Array<T>", ptr %this, i32 0, i32 2, !dbg !681
  %0 = load i64, ptr %field, align 1, !dbg !681, !range !429
  ret i64 %0, !dbg !682
}

declare !cj.param.layouts !455 nonnull align 8 dereferenceable(64) ptr addrspace(1) @"_CNat9Exception6<init>HRNat6StringE"(ptr addrspace(1) nonnull align 8 dereferenceable(64), ptr readonly captures(none), ptr) #12 gc "cangjie"

declare nonnull align 8 dereferenceable(40) ptr addrspace(1) @"_CNat13StringBuilder6<init>Hl"(ptr addrspace(1) nonnull align 8 dereferenceable(40), i64 noundef, ptr) #12 gc "cangjie"

declare !cj.param.layouts !683 void @_CNat13StringBuilder6appendHRNat6StringE(ptr noalias writable sret(%Unit.Type), ptr addrspace(1) nonnull align 8 dereferenceable(40), ptr readonly captures(none), ptr) #12 gc "cangjie"

declare void @_CNat13StringBuilder6appendHl(ptr noalias writable sret(%Unit.Type), ptr addrspace(1) nonnull align 8 dereferenceable(40), i64 noundef, ptr) #12 gc "cangjie"

declare void @_CNat13StringBuilder8toStringHv(ptr noalias writable sret(%"record.std.core:String"), ptr addrspace(1), ptr) #12 gc "cangjie"

declare void @"_CNatUarray$13rangeToStringHllllbbb"(ptr noalias writable sret(%"record.std.core:String"), i64 noundef, i64 noundef, i64 noundef, i64 noundef, i1 noundef, i1 noundef, i1 noundef) #12 gc "cangjie"

; Function Attrs: noinline
define ptr @_CGP2tvir2Hv(ptr %param) #28 gc "cangjie" personality ptr @"__cj_personality_v0$" {
allocas:
  br label %entry

entry:                                            ; preds = %allocas
  invoke void @tv.cjstring.materialize.0()
          to label %normalDest unwind label %reset.catch

normalDest:                                       ; preds = %entry
  invoke void @_CGP2tvifHv()
          to label %normalDest1 unwind label %reset.catch

normalDest1:                                      ; preds = %normalDest
  invoke void @_CGP2tvilHv()
          to label %normalDest2 unwind label %reset.catch

normalDest2:                                      ; preds = %normalDest1
  invoke void @_CGP2tviiHv()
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
  %10 = getelementptr inbounds nuw %struct.macro.reset.v2, ptr %param, i32 0, i32 0
  %11 = load ptr, ptr %10, align 1
  %12 = getelementptr inbounds nuw %struct.macro.reset.v2, ptr %param, i32 0, i32 1
  %13 = load ptr, ptr %12, align 1
  %14 = call ptr asm sideeffect "", "=r,0"(ptr addrspace(1) %post.throw) #36
  %15 = invoke ptr @_CN6rt_obj18rtObjGetTypeForAnyHPu(ptr %14)
          to label %normalDest4 unwind label %reset.export.catch

normalDest4:                                      ; preds = %reset.catch
  %16 = invoke ptr @_CN6rt_obj16rtObjGetTypeNameHPu(ptr %15)
          to label %normalDest5 unwind label %reset.export.catch

normalDest5:                                      ; preds = %normalDest4
  %17 = invoke i32 @_CNat20reportResetFailureV1HCNat3AnyEPhPuPu(ptr addrspace(1) %post.throw, ptr %16, ptr %13, ptr %11)
          to label %normalDest6 unwind label %reset.export.catch

normalDest6:                                      ; preds = %normalDest5
  %18 = icmp eq i32 %17, 0
  br i1 %18, label %reset.error.reported, label %reset.error.not.reported

reset.error.not.reported:                         ; preds = %normalDest6
  switch i32 %17, label %reset.export.unknown.status [
    i32 -1, label %reset.export.status.1
    i32 -2, label %reset.export.status.2
    i32 -3, label %reset.export.status.3
    i32 -4, label %reset.export.status.4
    i32 -5, label %reset.export.status.5
  ]

reset.export.status.1:                            ; preds = %reset.error.not.reported
  %19 = getelementptr inbounds nuw %struct.macro.reset.v2, ptr %param, i32 0, i32 0
  %20 = load ptr, ptr %19, align 1
  %21 = getelementptr inbounds nuw %struct.macro.reset.v2, ptr %param, i32 0, i32 1
  %22 = load ptr, ptr %21, align 1
  %23 = call i32 @wrapper.reset.notify.v2(ptr %20, ptr %22, i32 4, ptr null, i64 0, ptr @.macro.reset.v2.failure, i64 60)
  call void @llvm.cj.throw.exception(ptr addrspace(1) %post.throw) #35
  unreachable

reset.export.status.2:                            ; preds = %reset.error.not.reported
  %24 = getelementptr inbounds nuw %struct.macro.reset.v2, ptr %param, i32 0, i32 0
  %25 = load ptr, ptr %24, align 1
  %26 = getelementptr inbounds nuw %struct.macro.reset.v2, ptr %param, i32 0, i32 1
  %27 = load ptr, ptr %26, align 1
  %28 = call i32 @wrapper.reset.notify.v2(ptr %25, ptr %27, i32 4, ptr null, i64 0, ptr @.macro.reset.v2.failure.1, i64 60)
  call void @llvm.cj.throw.exception(ptr addrspace(1) %post.throw) #35
  unreachable

reset.export.status.3:                            ; preds = %reset.error.not.reported
  %29 = getelementptr inbounds nuw %struct.macro.reset.v2, ptr %param, i32 0, i32 0
  %30 = load ptr, ptr %29, align 1
  %31 = getelementptr inbounds nuw %struct.macro.reset.v2, ptr %param, i32 0, i32 1
  %32 = load ptr, ptr %31, align 1
  %33 = call i32 @wrapper.reset.notify.v2(ptr %30, ptr %32, i32 4, ptr null, i64 0, ptr @.macro.reset.v2.failure.2, i64 60)
  call void @llvm.cj.throw.exception(ptr addrspace(1) %post.throw) #35
  unreachable

reset.export.status.4:                            ; preds = %reset.error.not.reported
  %34 = getelementptr inbounds nuw %struct.macro.reset.v2, ptr %param, i32 0, i32 0
  %35 = load ptr, ptr %34, align 1
  %36 = getelementptr inbounds nuw %struct.macro.reset.v2, ptr %param, i32 0, i32 1
  %37 = load ptr, ptr %36, align 1
  %38 = call i32 @wrapper.reset.notify.v2(ptr %35, ptr %37, i32 3, ptr null, i64 0, ptr @.macro.reset.v2.failure.3, i64 60)
  call void @llvm.cj.throw.exception(ptr addrspace(1) %post.throw) #35
  unreachable

reset.export.status.5:                            ; preds = %reset.error.not.reported
  %39 = getelementptr inbounds nuw %struct.macro.reset.v2, ptr %param, i32 0, i32 0
  %40 = load ptr, ptr %39, align 1
  %41 = getelementptr inbounds nuw %struct.macro.reset.v2, ptr %param, i32 0, i32 1
  %42 = load ptr, ptr %41, align 1
  %43 = call i32 @wrapper.reset.notify.v2(ptr %40, ptr %42, i32 4, ptr null, i64 0, ptr @.macro.reset.v2.failure.4, i64 60)
  call void @llvm.cj.throw.exception(ptr addrspace(1) %post.throw) #35
  unreachable

reset.export.unknown.status:                      ; preds = %reset.error.not.reported
  %44 = getelementptr inbounds nuw %struct.macro.reset.v2, ptr %param, i32 0, i32 0
  %45 = load ptr, ptr %44, align 1
  %46 = getelementptr inbounds nuw %struct.macro.reset.v2, ptr %param, i32 0, i32 1
  %47 = load ptr, ptr %46, align 1
  %48 = call i32 @wrapper.reset.notify.v2(ptr %45, ptr %47, i32 4, ptr null, i64 0, ptr @.macro.reset.v2.failure.5, i64 98)
  call void @llvm.cj.throw.exception(ptr addrspace(1) %post.throw) #35
  unreachable

reset.error.reported:                             ; preds = %normalDest6
  ret ptr null

reset.export.catch:                               ; preds = %normalDest5, %normalDest4, %reset.catch
  %landingpad7 = landingpad token
          catch ptr null
  %exception.wrapper8 = call ptr @llvm.cj.get.exception.wrapper()
  %post.throw9 = call ptr addrspace(1) @llvm.cj.post.throw.exception(ptr %exception.wrapper8)
  %49 = getelementptr inbounds nuw %struct.macro.reset.v2, ptr %param, i32 0, i32 0
  %50 = load ptr, ptr %49, align 1
  %51 = getelementptr inbounds nuw %struct.macro.reset.v2, ptr %param, i32 0, i32 1
  %52 = load ptr, ptr %51, align 1
  %53 = call i32 @wrapper.reset.notify.v2(ptr %50, ptr %52, i32 4, ptr null, i64 0, ptr @.macro.reset.v2.failure.6, i64 73)
  call void @llvm.cj.throw.exception(ptr addrspace(1) %post.throw) #35
  unreachable
}

; Function Attrs: noinline
define void @_CGP2tvifHv() #28 gc "cangjie" personality ptr @"__cj_personality_v0$" {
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

; Function Attrs: nounwind
declare ptr @llvm.cj.get.exception.wrapper() #10

; Function Attrs: nounwind
declare ptr addrspace(1) @llvm.cj.post.throw.exception(ptr) #10

declare noundef i32 @_CNat20reportResetFailureV1HCNat3AnyEPhPuPu(ptr addrspace(1), ptr, ptr, ptr) #12 gc "cangjie"

declare ptr @_CN6rt_obj18rtObjGetTypeForAnyHPu(ptr) #31 gc "cangjie"

declare ptr @_CN6rt_obj16rtObjGetTypeNameHPu(ptr) #31 gc "cangjie"

declare i32 @CJ_MCC_PackageInitBegin(ptr, ptr, i32, ptr) #27

; Function Attrs: nounwind
declare void @CJ_MCC_PackageInitComplete(ptr) #32

; Function Attrs: nounwind
declare void @CJ_MCC_PackageInitFail(ptr, i32) #32

; Function Attrs: noreturn nounwind
declare void @CJ_MCC_PackageInitAbort(ptr, ptr, i32, i32) #33

; Function Attrs: nocallback nofree nosync nounwind willreturn memory(argmem: readwrite)
declare void @llvm.memcpy.p1.p0.i64(ptr addrspace(1) noalias writeonly captures(none), ptr noalias readonly captures(none), i64, i1 immarg) #23

; Function Attrs: nounwind willreturn memory(argmem: readwrite)
declare void @llvm.cj.gcwrite.static.ref(ptr addrspace(1), ptr captures(none)) #20

define private ptr @"tv:Color.Ctor_0.Fn"(i32 %0, ptr %1) unnamed_addr #34 {
entry:
  ret ptr @"tv:Color:0.ti"
}

define private ptr @"tv:Color.Ctor_1.Fn"(i32 %0, ptr %1) unnamed_addr #34 {
entry:
  ret ptr @"tv:Color:1.ti"
}

define private ptr @"tv:Color.Ctor_2.Fn"(i32 %0, ptr %1) unnamed_addr #34 {
entry:
  ret ptr @"tv:Color:2.ti"
}

define private ptr @"tv:Color.Ctor_3.Fn"(i32 %0, ptr %1) unnamed_addr #34 {
entry:
  ret ptr @"tv:Color:3.ti"
}

define private ptr @"tv:Token.Ctor_0.Fn"(i32 %0, ptr %1) unnamed_addr #34 {
entry:
  ret ptr @"tv:Token:0.ti"
}

define private ptr @"tv:Token.Ctor_1.Fn"(i32 %0, ptr %1) unnamed_addr #34 {
entry:
  ret ptr @"tv:Token:1.ti"
}

define private ptr @"tv:Token.Ctor_2.Fn"(i32 %0, ptr %1) unnamed_addr #34 {
entry:
  ret ptr @"tv:Token:2.ti"
}

attributes #0 = { "CFileKlass" "NotModifiableClass" }
attributes #1 = { "CFileKlass" }
attributes #2 = { "CJTIOffsets" }
attributes #3 = { "CJTypeName" }
attributes #4 = { "CJTIFields" }
attributes #5 = { "CJGlobalValue" }
attributes #6 = { "cjstring_literal" }
attributes #7 = { "CJTITypeArgs" }
attributes #8 = { minsize noinline optsize "frame-pointer"="all" "no-realign-stack" }
attributes #9 = { minsize optsize "frame-pointer"="all" "no-realign-stack" }
attributes #10 = { nounwind }
attributes #11 = { minsize noinline optsize "cj.string.materialize" "frame-pointer"="all" "no-realign-stack" }
attributes #12 = { "frame-pointer"="all" "no-realign-stack" }
attributes #13 = { "frame-pointer"="all" "no-realign-stack" "record_mut" "thisParamHasBP" }
attributes #14 = { inlinehint "frame-pointer"="all" "no-realign-stack" }
attributes #15 = { cold minsize noinline noreturn optsize "frame-pointer"="all" "no-realign-stack" }
attributes #16 = { nounwind willreturn memory(argmem: read) }
attributes #17 = { noinline "cj.exception.factory" "frame-pointer"="all" "no-realign-stack" }
attributes #18 = { nounwind willreturn memory(argmem: write) }
attributes #19 = { nocallback nofree nosync nounwind willreturn memory(none) }
attributes #20 = { nounwind willreturn memory(argmem: readwrite) }
attributes #21 = { nounwind memory(argmem: readwrite) }
attributes #22 = { nocallback nocreateundeforpoison nofree nosync nounwind speculatable willreturn memory(none) }
attributes #23 = { nocallback nofree nosync nounwind willreturn memory(argmem: readwrite) }
attributes #24 = { inlinehint "frame-pointer"="all" "hasWithTIWrapper" "no-realign-stack" "record_mut" "thisParamHasBP" }
attributes #25 = { "frame-pointer"="all" "hasWithTIWrapper" "no-realign-stack" }
attributes #26 = { "frame-pointer"="all" "no-realign-stack" "thisParamHasTI" }
attributes #27 = { "cj-runtime" }
attributes #28 = { noinline "frame-pointer"="all" "no-realign-stack" }
attributes #29 = { noinline }
attributes #30 = { noinline "cj2c" }
attributes #31 = { "frame-pointer"="all" "gc-leaf-function" "no-realign-stack" }
attributes #32 = { nounwind "cj-runtime" }
attributes #33 = { noreturn nounwind "cj-runtime" }
attributes #34 = { "native-interface-fn" }
attributes #35 = { cold }
attributes #36 = { "gc-leaf-function" }

!llvm.module.flags = !{!83, !84, !85, !86, !87, !88, !89}
!llvm.dbg.cu = !{!90}
!pkg_init_func = !{!92}
!pkg_info = !{!93}
!types = !{!1, !17, !27, !43}
!functions = !{!94, !97, !100, !103, !106, !107, !110, !114, !118, !120, !123, !127, !128, !131, !134, !137, !138, !139, !140, !144, !147, !149, !152, !153, !154, !155, !156, !160, !161, !164, !167, !170, !172, !174, !176, !177, !179, !181, !184, !185, !186, !187, !188, !189, !190, !191, !192}
!global_variables = !{}

!0 = !{%"record.tv:Leaf" undef}
!1 = !{!"tv:Leaf.ti", !"", !2, !7, !8, !7, !15}
!2 = !{!3, !5, !6}
!3 = !{i32 0, !"a", !4}
!4 = !{!"immutable", !"public", !"reflectVersion1", !"none"}
!5 = !{i32 1, !"b", !4}
!6 = !{i32 2, !"c", !4}
!7 = !{}
!8 = !{!9}
!9 = !{!"init", !"Unit.ti", !"_CN2tv4Leaf6<init>Hals", !10, !7, !15}
!10 = !{!11, !13, !14}
!11 = !{!"a", !"Int8.ti", !12}
!12 = !{!"reflectVersion1", !"none"}
!13 = !{!"b", !"Int64.ti", !12}
!14 = !{!"c", !"Int16.ti", !12}
!15 = !{!"public", !"reflectVersion1", !"none"}
!16 = !{%"record.tv:Tree" undef}
!17 = !{!"tv:Tree.ti", !"", !18, !7, !21, !7, !15}
!18 = !{!19, !20}
!19 = !{i32 0, !"tag", !4}
!20 = !{i32 1, !"leaf", !4}
!21 = !{!22}
!22 = !{!"init", !"Unit.ti", !"_CN2tv4Tree6<init>HiRNY_4LeafE", !23, !7, !15}
!23 = !{!24, !25}
!24 = !{!"tag", !"Int32.ti", !12}
!25 = !{!"leaf", !"tv:Leaf.ti", !12}
!26 = !{%enum.Trivial undef}
!27 = !{!"tv:Color.ti", !28, !"", !7, !7, !33, !34}
!28 = !{!29, !30, !31, !32}
!29 = !{!"Red", !"tv:Color.Ctor_0.Fn"}
!30 = !{!"Green", !"tv:Color.Ctor_1.Fn"}
!31 = !{!"Blue", !"tv:Color.Ctor_2.Fn"}
!32 = !{!"Gray", !"tv:Color.Ctor_3.Fn"}
!33 = !{!"", !"", !"", !""}
!34 = !{!"enumKind0", !"public", !"reflectVersion1", !"reflectVersion2", !"none"}
!35 = !{%"ObjLayout.tv:Color:0" undef}
!36 = !{!37}
!37 = !{!"enumCtor", !"none"}
!38 = !{%Int32.Type undef}
!39 = !{%"ObjLayout.tv:Color:1" undef}
!40 = !{%"ObjLayout.tv:Color:2" undef}
!41 = !{%"ObjLayout.tv:Color:3" undef}
!42 = !{%"enum.tv:Token" undef}
!43 = !{!"tv:Token.ti", !44, !"", !7, !7, !48, !49}
!44 = !{!45, !46, !47}
!45 = !{!"Empty", !"tv:Token.Ctor_0.Fn"}
!46 = !{!"Number", !"tv:Token.Ctor_1.Fn"}
!47 = !{!"Small", !"tv:Token.Ctor_2.Fn"}
!48 = !{!"", !"", !""}
!49 = !{!"enumKind3", !"public", !"reflectVersion1", !"reflectVersion2", !"none"}
!50 = !{%"ObjLayout.tv:Token:0" undef}
!51 = !{%"ObjLayout.tv:Token:1" undef}
!52 = !{%Int64.Type undef}
!53 = !{%"ObjLayout.tv:Token:2" undef}
!54 = !{%Int16.Type undef}
!55 = !{!"b"}
!56 = !{%"ObjLayout.std.core:IndexOutOfBoundsException" undef}
!57 = !{%"ObjLayout.std.core:ArrayIterator<T>" undef}
!58 = !{%ArrayLayout.refArray undef}
!59 = !{%"ObjLayout.std.core:IllegalArgumentException" undef}
!60 = !{%"record.std.core:Array<T>" undef}
!61 = !{%ArrayLayout.UInt8 undef}
!62 = !{%ArrayLayout.Int64 undef}
!63 = !{%"ObjLayout.std.core:Exception" undef}
!64 = !{%"ObjLayout.std.core:StringBuilder" undef}
!65 = !{%UInt8.Type undef}
!66 = !{%"ObjLayout.std.core:StackTraceElement" undef}
!67 = !{%"ObjLayout.std.core:Iterator<T>" undef}
!68 = !{%"ObjLayout.std.core:Object" undef}
!69 = !{%Int8.Type undef}
!70 = !{%Unit.Type undef}
!71 = !{%UInt32.Type undef}
!72 = !{%UInt64.Type undef}
!73 = !{%"Tuple<Int8,Int64,Int32>" undef}
!74 = !{%Bool.Type undef}
!75 = !{%"Tuple<Int64,Int64>" undef}
!76 = !{%UInt16.Type undef}
!77 = !{%"Tuple<Int8,Tuple<Int16,Int32>,Int64>" undef}
!78 = !{%"enum.std.core:Option<Int64>" undef}
!79 = !{%enum.OptionLike.Ref undef}
!80 = !{%"enum.std.core:Option<Int32>" undef}
!81 = !{%VArray.0a undef}
!82 = !{%"Tuple<Int16,Int32>" undef}
!83 = !{i32 2, !"CJBC", i32 1}
!84 = !{i32 2, !"Cangjie_OPT", i32 0}
!85 = !{i32 2, !"CJ.CangjieRuntimeABI", i32 1}
!86 = !{i32 2, !"CJ.NativeRuntimeABI", i32 1}
!87 = !{i32 2, !"RtLibUseGOT", i32 1}
!88 = !{i32 2, !"Debug Info Version", i32 3}
!89 = !{i32 2, !"Dwarf Version", i32 4}
!90 = distinct !DICompileUnit(language: DW_LANG_C_plus_plus_14, file: !91, producer: "Cangjie Compiler", isOptimized: false, runtimeVersion: 0, emissionKind: FullDebug, splitDebugInlining: false)
!91 = !DIFile(filename: "0-tv", directory: ".")
!92 = !{!"_CGP2tviiHv"}
!93 = !{i32 1, !"", !"tv", !"tv", !"tv_tv", !""}
!94 = !{!"toUnsigned", !"UInt32.ti", !"_CN2tv10toUnsignedHa", !95, !7, !15}
!95 = !{!96}
!96 = !{!"x", !"Int8.ti", !12}
!97 = !{!"reinterpret", !"Int64.ti", !"_CN2tv11reinterpretHm", !98, !7, !15}
!98 = !{!99}
!99 = !{!"x", !"UInt64.ti", !12}
!100 = !{!"tag", !"Int32.ti", !"_CN2tv3tagHRNY_4TreeE", !101, !7, !15}
!101 = !{!102}
!102 = !{!"x", !"tv:Tree.ti", !12}
!103 = !{!"tup", !"Int32.ti", !"_CN2tv3tupHT2_aliE", !104, !7, !15}
!104 = !{!105}
!105 = !{!"x", !"Tuple<Int8,Int64,Int32>.ti", !12}
!106 = !{!"deep", !"Int16.ti", !"_CN2tv4deepHRNY_4TreeE", !101, !7, !15}
!107 = !{!"last", !"Int16.ti", !"_CN2tv4lastHRNY_4LeafE", !108, !7, !15}
!108 = !{!109}
!109 = !{!"x", !"tv:Leaf.ti", !12}
!110 = !{!"left", !"Int64.ti", !"_CN2tv4leftHll", !111, !7, !15}
!111 = !{!112, !113}
!112 = !{!"x", !"Int64.ti", !12}
!113 = !{!"y", !"Int64.ti", !12}
!114 = !{!"less", !"Bool.ti", !"_CN2tv4lessHii", !115, !7, !15}
!115 = !{!116, !117}
!116 = !{!"x", !"Int32.ti", !12}
!117 = !{!"y", !"Int32.ti", !12}
!118 = !{!"many", !"Int32.ti", !"_CN2tv4manyHl", !119, !7, !15}
!119 = !{!112}
!120 = !{!"pair", !"Int64.ti", !"_CN2tv4pairHT1_llE", !121, !7, !15}
!121 = !{!122}
!122 = !{!"x", !"Tuple<Int64,Int64>.ti", !12}
!123 = !{!"pick", !"UInt64.ti", !"_CN2tv4pickHmmm", !124, !7, !15}
!124 = !{!99, !125, !126}
!125 = !{!"y", !"UInt64.ti", !12}
!126 = !{!"z", !"UInt64.ti", !12}
!127 = !{!"wide", !"Int64.ti", !"_CN2tv4wideHa", !95, !7, !15}
!128 = !{!"above", !"Bool.ti", !"_CN2tv5aboveHaa", !129, !7, !15}
!129 = !{!96, !130}
!130 = !{!"y", !"Int8.ti", !12}
!131 = !{!"clamp", !"Int16.ti", !"_CN2tv5clampHs", !132, !7, !15}
!132 = !{!133}
!133 = !{!"x", !"Int16.ti", !12}
!134 = !{!"color", !"Int32.ti", !"_CN2tv5colorHNNY_5ColorE", !135, !7, !15}
!135 = !{!136}
!136 = !{!"x", !"tv:Color.ti", !12}
!137 = !{!"combo", !"Int32.ti", !"_CN2tv5comboHii", !115, !7, !15}
!138 = !{!"field", !"Int64.ti", !"_CN2tv5fieldHRNY_4LeafE", !108, !7, !15}
!139 = !{!"first", !"Int8.ti", !"_CN2tv5firstHRNY_4LeafE", !108, !7, !15}
!140 = !{!"leftU", !"UInt32.ti", !"_CN2tv5leftUHjh", !141, !7, !15}
!141 = !{!142, !143}
!142 = !{!"x", !"UInt32.ti", !12}
!143 = !{!"y", !"UInt8.ti", !12}
!144 = !{!"lessU", !"Bool.ti", !"_CN2tv5lessUHjj", !145, !7, !15}
!145 = !{!142, !146}
!146 = !{!"y", !"UInt32.ti", !12}
!147 = !{!"right", !"Int32.ti", !"_CN2tv5rightHia", !148, !7, !15}
!148 = !{!116, !130}
!149 = !{!"token", !"Int64.ti", !"_CN2tv5tokenHNNY_5TokenE", !150, !7, !15}
!150 = !{!151}
!151 = !{!"x", !"tv:Token.ti", !12}
!152 = !{!"affine", !"UInt32.ti", !"_CN2tv6affineHjj", !145, !7, !15}
!153 = !{!"atMost", !"Bool.ti", !"_CN2tv6atMostHll", !111, !7, !15}
!154 = !{!"choose", !"Int32.ti", !"_CN2tv6chooseHii", !115, !7, !15}
!155 = !{!"deeper", !"Int64.ti", !"_CN2tv6deeperHRNY_4TreeE", !101, !7, !15}
!156 = !{!"equalU", !"Bool.ti", !"_CN2tv6equalUHtt", !157, !7, !15}
!157 = !{!158, !159}
!158 = !{!"x", !"UInt16.ti", !12}
!159 = !{!"y", !"UInt16.ti", !12}
!160 = !{!"narrow", !"UInt8.ti", !"_CN2tv6narrowHl", !119, !7, !15}
!161 = !{!"nested", !"Int32.ti", !"_CN2tv6nestedHT2_aT1_siElE", !162, !7, !15}
!162 = !{!163}
!163 = !{!"x", !"Tuple<Int8,Tuple<Int16,Int32>,Int64>.ti", !12}
!164 = !{!"optInt", !"Int64.ti", !"_CN2tv6optIntHNNat6OptionIlE", !165, !7, !15}
!165 = !{!166}
!166 = !{!"x", !"std.core:Option<Int64>.ti", !12}
!167 = !{!"optRef", !"Int32.ti", !"_CN2tv6optRefHNNat6OptionICNat6ObjectEE", !168, !7, !15}
!168 = !{!169}
!169 = !{!"x", !"std.core:Option<std.core:Object>.ti", !12}
!170 = !{!"rightU", !"UInt16.ti", !"_CN2tv6rightUHtl", !171, !7, !15}
!171 = !{!158, !113}
!172 = !{!"sparse", !"Int32.ti", !"_CN2tv6sparseHi", !173, !7, !15}
!173 = !{!116}
!174 = !{!"widenU", !"UInt64.ti", !"_CN2tv6widenUHt", !175, !7, !15}
!175 = !{!158}
!176 = !{!"addByte", !"Int8.ti", !"_CN2tv7addByteHaa", !129, !7, !15}
!177 = !{!"atLeast", !"Bool.ti", !"_CN2tv7atLeastHmm", !178, !7, !15}
!178 = !{!99, !125}
!179 = !{!"narrowS", !"Int16.ti", !"_CN2tv7narrowSHj", !180, !7, !15}
!180 = !{!142}
!181 = !{!"optWord", !"Int32.ti", !"_CN2tv7optWordHNNat6OptionIiE", !182, !7, !15}
!182 = !{!183}
!183 = !{!"x", !"std.core:Option<Int32>.ti", !12}
!184 = !{!"product", !"Int64.ti", !"_CN2tv7productHll", !111, !7, !15}
!185 = !{!"subWord", !"UInt16.ti", !"_CN2tv7subWordHtt", !157, !7, !15}
!186 = !{!"quotient", !"Int32.ti", !"_CN2tv8quotientHii", !115, !7, !15}
!187 = !{!"toSigned", !"Int64.ti", !"_CN2tv8toSignedHj", !180, !7, !15}
!188 = !{!"different", !"Bool.ti", !"_CN2tv9differentHii", !115, !7, !15}
!189 = !{!"noneFirst", !"Bool.ti", !"_CN2tv9noneFirstHNNat6OptionICNat6ObjectEE", !168, !7, !15}
!190 = !{!"quotientU", !"UInt64.ti", !"_CN2tv9quotientUHmm", !178, !7, !15}
!191 = !{!"roundTrip", !"Int32.ti", !"_CN2tv9roundTripHl", !119, !7, !15}
!192 = !{!"tokenKind", !"Int32.ti", !"_CN2tv9tokenKindHNNY_5TokenE", !150, !7, !15}
!193 = distinct !DISubprogram(scope: !195, file: !194, type: !196, flags: DIFlagArtificial | DIFlagPrototyped, spFlags: DISPFlagDefinition, unit: !90)
!194 = !DIFile(filename: "", directory: "")
!195 = !DINamespace(name: "tv", scope: null)
!196 = !DISubroutineType(types: !7)
!197 = !DILocation(line: 0, scope: !193, isImplicitCode: true)
!198 = distinct !DISubprogram(scope: !195, file: !194, type: !196, flags: DIFlagArtificial | DIFlagPrototyped, spFlags: DISPFlagDefinition, unit: !90)
!199 = !DILocation(line: 0, scope: !198, isImplicitCode: true)
!200 = distinct !DISubprogram(scope: !195, file: !194, type: !196, flags: DIFlagArtificial | DIFlagPrototyped, spFlags: DISPFlagDefinition, unit: !90)
!201 = !DILocation(line: 0, scope: !200)
!202 = !DILocation(line: 0, scope: !200, isImplicitCode: true)
!203 = distinct !DISubprogram(scope: !195, file: !194, type: !196, flags: DIFlagArtificial | DIFlagPrototyped, spFlags: DISPFlagDefinition, unit: !90)
!204 = !DILocation(line: 0, scope: !203)
!205 = !DILocation(line: 0, scope: !203, isImplicitCode: true)
!206 = distinct !DISubprogram(scope: !195, file: !207, line: 19, type: !196, scopeLine: 19, flags: DIFlagPrototyped, spFlags: DISPFlagDefinition, unit: !90)
!207 = !DIFile(filename: "tv.cj", directory: "/tmp/wave29_step_abc/chir_to_llvm_tv/compile-wmw8kbh2")
!208 = !DILocation(line: 19, column: 43, scope: !206)
!209 = distinct !DISubprogram(scope: !195, file: !207, line: 21, type: !196, scopeLine: 21, flags: DIFlagPrototyped, spFlags: DISPFlagDefinition, unit: !90)
!210 = !DILocation(line: 21, column: 45, scope: !209)
!211 = distinct !DISubprogram(scope: !195, file: !207, line: 70, type: !196, scopeLine: 70, flags: DIFlagPrototyped, spFlags: DISPFlagDefinition, unit: !90)
!212 = !{i32 0, %"record.tv:Tree" undef}
!213 = !DILocation(line: 70, column: 35, scope: !211)
!214 = distinct !DISubprogram(scope: !195, file: !207, line: 71, type: !196, scopeLine: 71, flags: DIFlagPrototyped, spFlags: DISPFlagDefinition, unit: !90)
!215 = !{i32 0, %"Tuple<Int8,Int64,Int32>" undef}
!216 = !DILocation(line: 71, column: 51, scope: !214)
!217 = distinct !DISubprogram(scope: !195, file: !207, line: 7, type: !196, scopeLine: 7, flags: DIFlagPrototyped, spFlags: DISPFlagDefinition, unit: !90)
!218 = !DILocation(line: 7, column: 48, scope: !217)
!219 = !DILocation(line: 7, column: 60, scope: !217)
!220 = !DILocation(line: 7, column: 72, scope: !217)
!221 = !DILocation(line: 7, column: 83, scope: !217)
!222 = distinct !DISubprogram(scope: !195, file: !207, line: 12, type: !196, scopeLine: 12, flags: DIFlagPrototyped, spFlags: DISPFlagDefinition, unit: !90)
!223 = !{i32 3, %"record.tv:Leaf" undef}
!224 = !DILocation(line: 12, column: 43, scope: !222)
!225 = !DILocation(line: 12, column: 59, scope: !222)
!226 = !DILocation(line: 12, column: 76, scope: !222)
!227 = distinct !DISubprogram(scope: !195, file: !207, line: 68, type: !196, scopeLine: 68, flags: DIFlagPrototyped, spFlags: DISPFlagDefinition, unit: !90)
!228 = !DILocation(line: 68, column: 36, scope: !227)
!229 = distinct !DISubprogram(scope: !195, file: !207, line: 67, type: !196, scopeLine: 67, flags: DIFlagPrototyped, spFlags: DISPFlagDefinition, unit: !90)
!230 = !{i32 0, %"record.tv:Leaf" undef}
!231 = !DILocation(line: 67, column: 36, scope: !229)
!232 = distinct !DISubprogram(scope: !195, file: !207, line: 41, type: !196, scopeLine: 41, flags: DIFlagPrototyped, spFlags: DISPFlagDefinition, unit: !90)
!233 = !DILocation(line: 41, column: 47, scope: !232)
!234 = !{!"branch_weights", i32 1, i32 2000}
!235 = !{i32 0, %"record.std.core:String" undef}
!236 = distinct !DISubprogram(scope: !195, file: !207, line: 25, type: !196, scopeLine: 25, flags: DIFlagPrototyped, spFlags: DISPFlagDefinition, unit: !90)
!237 = !DILocation(line: 25, column: 46, scope: !236)
!238 = distinct !DISubprogram(scope: !195, file: !207, line: 50, type: !196, scopeLine: 50, flags: DIFlagPrototyped, spFlags: DISPFlagDefinition, unit: !90)
!239 = !DILocation(line: 51, column: 5, scope: !238)
!240 = !DILocation(line: 0, scope: !241, isImplicitCode: true)
!241 = distinct !DILexicalBlock(scope: !238, file: !207, line: 51, column: 69)
!242 = !DILocation(line: 51, scope: !238)
!243 = !DILocation(line: 0, scope: !244, isImplicitCode: true)
!244 = distinct !DILexicalBlock(scope: !238, file: !207, line: 51, column: 27)
!245 = !DILocation(line: 0, scope: !246, isImplicitCode: true)
!246 = distinct !DILexicalBlock(scope: !238, file: !207, line: 51, column: 41)
!247 = !DILocation(line: 0, scope: !248, isImplicitCode: true)
!248 = distinct !DILexicalBlock(scope: !238, file: !207, line: 51, column: 55)
!249 = distinct !DISubprogram(scope: !195, file: !207, line: 73, type: !196, scopeLine: 73, flags: DIFlagPrototyped, spFlags: DISPFlagDefinition, unit: !90)
!250 = !{i32 0, %"Tuple<Int64,Int64>" undef}
!251 = !DILocation(line: 73, column: 46, scope: !249)
!252 = !DILocation(line: 73, column: 53, scope: !249)
!253 = distinct !DISubprogram(scope: !195, file: !207, line: 47, type: !196, scopeLine: 47, flags: DIFlagPrototyped, spFlags: DISPFlagDefinition, unit: !90)
!254 = !DILocation(line: 48, column: 9, scope: !253)
!255 = !DILocation(line: 48, column: 5, scope: !253)
!256 = !DILocation(line: 48, column: 23, scope: !253)
!257 = !DILocation(line: 48, column: 19, scope: !253)
!258 = !DILocation(line: 0, scope: !253, isImplicitCode: true)
!259 = !DILocation(line: 48, column: 61, scope: !253)
!260 = !DILocation(line: 48, column: 57, scope: !253)
!261 = distinct !DISubprogram(scope: !195, file: !207, line: 17, type: !196, scopeLine: 17, flags: DIFlagPrototyped, spFlags: DISPFlagDefinition, unit: !90)
!262 = !DILocation(line: 17, column: 36, scope: !261)
!263 = distinct !DISubprogram(scope: !195, file: !207, line: 27, type: !196, scopeLine: 27, flags: DIFlagPrototyped, spFlags: DISPFlagDefinition, unit: !90)
!264 = !DILocation(line: 27, column: 45, scope: !263)
!265 = distinct !DISubprogram(scope: !195, file: !207, line: 44, type: !196, scopeLine: 44, flags: DIFlagPrototyped, spFlags: DISPFlagDefinition, unit: !90)
!266 = !DILocation(line: 45, column: 9, scope: !265)
!267 = !DILocation(line: 45, column: 5, scope: !265)
!268 = !DILocation(line: 0, scope: !265, isImplicitCode: true)
!269 = !DILocation(line: 45, column: 33, scope: !265)
!270 = !DILocation(line: 45, column: 29, scope: !265)
!271 = distinct !DISubprogram(scope: !195, file: !207, line: 56, type: !196, scopeLine: 56, flags: DIFlagPrototyped, spFlags: DISPFlagDefinition, unit: !90)
!272 = !DILocation(line: 57, column: 5, scope: !271)
!273 = !DILocation(line: 0, scope: !271, isImplicitCode: true)
!274 = !DILocation(line: 0, scope: !275, isImplicitCode: true)
!275 = distinct !DILexicalBlock(scope: !271, file: !207, line: 57, column: 29)
!276 = !DILocation(line: 57, scope: !271)
!277 = !DILocation(line: 0, scope: !278, isImplicitCode: true)
!278 = distinct !DILexicalBlock(scope: !271, file: !207, line: 57, column: 47)
!279 = !DILocation(line: 0, scope: !280, isImplicitCode: true)
!280 = distinct !DILexicalBlock(scope: !271, file: !207, line: 57, column: 64)
!281 = !DILocation(line: 0, scope: !282, isImplicitCode: true)
!282 = distinct !DILexicalBlock(scope: !271, file: !207, line: 57, column: 81)
!283 = distinct !DISubprogram(scope: !195, file: !207, line: 38, type: !196, scopeLine: 38, flags: DIFlagPrototyped, spFlags: DISPFlagDefinition, unit: !90)
!284 = !DILocation(line: 38, column: 49, scope: !283)
!285 = !DILocation(line: 38, column: 59, scope: !283)
!286 = !DILocation(line: 38, column: 48, scope: !283)
!287 = distinct !DISubprogram(scope: !195, file: !207, line: 66, type: !196, scopeLine: 66, flags: DIFlagPrototyped, spFlags: DISPFlagDefinition, unit: !90)
!288 = !DILocation(line: 66, column: 37, scope: !287)
!289 = distinct !DISubprogram(scope: !195, file: !207, line: 65, type: !196, scopeLine: 65, flags: DIFlagPrototyped, spFlags: DISPFlagDefinition, unit: !90)
!290 = !DILocation(line: 65, column: 36, scope: !289)
!291 = distinct !DISubprogram(scope: !195, file: !207, line: 42, type: !196, scopeLine: 42, flags: DIFlagPrototyped, spFlags: DISPFlagDefinition, unit: !90)
!292 = !DILocation(line: 42, column: 50, scope: !291)
!293 = distinct !DISubprogram(scope: !195, file: !207, line: 26, type: !196, scopeLine: 26, flags: DIFlagPrototyped, spFlags: DISPFlagDefinition, unit: !90)
!294 = !DILocation(line: 26, column: 49, scope: !293)
!295 = distinct !DISubprogram(scope: !195, file: !207, line: 39, type: !196, scopeLine: 39, flags: DIFlagPrototyped, spFlags: DISPFlagDefinition, unit: !90)
!296 = !DILocation(line: 39, column: 47, scope: !295)
!297 = distinct !DISubprogram(scope: !195, file: !207, line: 59, type: !196, scopeLine: 59, flags: DIFlagPrototyped, spFlags: DISPFlagDefinition, unit: !90)
!298 = !DILocation(line: 0, scope: !297, isImplicitCode: true)
!299 = !{i32 0, i32 3}
!300 = !DILocation(line: 60, column: 5, scope: !301)
!301 = distinct !DILexicalBlock(scope: !297, file: !207, line: 60, column: 5)
!302 = !DILocation(line: 0, scope: !301, isImplicitCode: true)
!303 = !DILocation(line: 0, scope: !304, isImplicitCode: true)
!304 = distinct !DILexicalBlock(scope: !297, file: !207, line: 60, column: 30)
!305 = !DILocation(line: 60, column: 5, scope: !297)
!306 = !DILocation(line: 0, scope: !307, isImplicitCode: true)
!307 = distinct !DILexicalBlock(scope: !297, file: !207, line: 60, column: 52)
!308 = !DILocation(line: 60, column: 72, scope: !309)
!309 = distinct !DILexicalBlock(scope: !297, file: !207, line: 60, column: 72)
!310 = !DILocation(line: 0, scope: !309, isImplicitCode: true)
!311 = distinct !DISubprogram(scope: !195, file: !207, line: 35, type: !196, scopeLine: 35, flags: DIFlagPrototyped, spFlags: DISPFlagDefinition, unit: !90)
!312 = !DILocation(line: 35, column: 52, scope: !311)
!313 = distinct !DISubprogram(scope: !195, file: !207, line: 29, type: !196, scopeLine: 29, flags: DIFlagPrototyped, spFlags: DISPFlagDefinition, unit: !90)
!314 = !DILocation(line: 29, column: 48, scope: !313)
!315 = distinct !DISubprogram(scope: !195, file: !207, line: 43, type: !196, scopeLine: 43, flags: DIFlagPrototyped, spFlags: DISPFlagDefinition, unit: !90)
!316 = !DILocation(line: 43, column: 53, scope: !315)
!317 = !DILocation(line: 43, column: 49, scope: !315)
!318 = !DILocation(line: 43, column: 62, scope: !315)
!319 = !DILocation(line: 0, scope: !315, isImplicitCode: true)
!320 = !DILocation(line: 43, column: 77, scope: !315)
!321 = distinct !DISubprogram(scope: !195, file: !207, line: 69, type: !196, scopeLine: 69, flags: DIFlagPrototyped, spFlags: DISPFlagDefinition, unit: !90)
!322 = !DILocation(line: 69, column: 38, scope: !321)
!323 = distinct !DISubprogram(scope: !195, file: !207, line: 30, type: !196, scopeLine: 30, flags: DIFlagPrototyped, spFlags: DISPFlagDefinition, unit: !90)
!324 = !DILocation(line: 30, column: 50, scope: !323)
!325 = distinct !DISubprogram(scope: !195, file: !207, line: 22, type: !196, scopeLine: 22, flags: DIFlagPrototyped, spFlags: DISPFlagDefinition, unit: !90)
!326 = !DILocation(line: 22, column: 39, scope: !325)
!327 = distinct !DISubprogram(scope: !195, file: !207, line: 72, type: !196, scopeLine: 72, flags: DIFlagPrototyped, spFlags: DISPFlagDefinition, unit: !90)
!328 = !{i32 0, %"Tuple<Int8,Tuple<Int16,Int32>,Int64>" undef}
!329 = !DILocation(line: 72, column: 63, scope: !327)
!330 = distinct !DISubprogram(scope: !195, file: !207, line: 74, type: !196, scopeLine: 74, flags: DIFlagPrototyped, spFlags: DISPFlagDefinition, unit: !90)
!331 = !{i32 0, %"enum.std.core:Option<Int64>" undef}
!332 = !DILocation(line: 0, scope: !330, isImplicitCode: true)
!333 = !DILocation(line: 75, column: 5, scope: !334)
!334 = distinct !DILexicalBlock(scope: !330, file: !207, line: 75, column: 5)
!335 = !DILocation(line: 0, scope: !334, isImplicitCode: true)
!336 = !DILocation(line: 0, scope: !337, isImplicitCode: true)
!337 = distinct !DILexicalBlock(scope: !330, file: !207, line: 75, column: 33)
!338 = !DILocation(line: 75, column: 5, scope: !330)
!339 = !DILocation(line: 0, scope: !340, isImplicitCode: true)
!340 = distinct !DILexicalBlock(scope: !330, file: !207, line: 75, column: 49)
!341 = distinct !DISubprogram(scope: !195, file: !207, line: 80, type: !196, scopeLine: 80, flags: DIFlagPrototyped, spFlags: DISPFlagDefinition, unit: !90)
!342 = !DILocation(line: 0, scope: !341, isImplicitCode: true)
!343 = !DILocation(line: 81, column: 5, scope: !344)
!344 = distinct !DILexicalBlock(scope: !341, file: !207, line: 81, column: 5)
!345 = !DILocation(line: 0, scope: !344, isImplicitCode: true)
!346 = !DILocation(line: 0, scope: !347, isImplicitCode: true)
!347 = distinct !DILexicalBlock(scope: !341, file: !207, line: 81, column: 33)
!348 = !DILocation(line: 81, column: 5, scope: !341)
!349 = !DILocation(line: 0, scope: !350, isImplicitCode: true)
!350 = distinct !DILexicalBlock(scope: !341, file: !207, line: 81, column: 50)
!351 = distinct !DISubprogram(scope: !195, file: !207, line: 40, type: !196, scopeLine: 40, flags: DIFlagPrototyped, spFlags: DISPFlagDefinition, unit: !90)
!352 = !DILocation(line: 40, column: 51, scope: !351)
!353 = distinct !DISubprogram(scope: !195, file: !207, line: 53, type: !196, scopeLine: 53, flags: DIFlagPrototyped, spFlags: DISPFlagDefinition, unit: !90)
!354 = !DILocation(line: 53, column: 20, scope: !353)
!355 = !DILocation(line: 54, column: 5, scope: !353)
!356 = !DILocation(line: 0, scope: !357, isImplicitCode: true)
!357 = distinct !DILexicalBlock(scope: !353, file: !207, line: 54, column: 105)
!358 = !DILocation(line: 54, scope: !353)
!359 = !DILocation(line: 54, column: 43, scope: !360)
!360 = distinct !DILexicalBlock(scope: !353, file: !207, line: 54, column: 45)
!361 = !DILocation(line: 0, scope: !360, isImplicitCode: true)
!362 = !DILocation(line: 54, column: 58, scope: !363)
!363 = distinct !DILexicalBlock(scope: !353, file: !207, line: 54, column: 60)
!364 = !DILocation(line: 0, scope: !363, isImplicitCode: true)
!365 = !DILocation(line: 54, column: 74, scope: !366)
!366 = distinct !DILexicalBlock(scope: !353, file: !207, line: 54, column: 76)
!367 = !DILocation(line: 0, scope: !366, isImplicitCode: true)
!368 = !DILocation(line: 54, column: 90, scope: !369)
!369 = distinct !DILexicalBlock(scope: !353, file: !207, line: 54, column: 92)
!370 = !DILocation(line: 0, scope: !369, isImplicitCode: true)
!371 = !DILocation(line: 54, column: 28, scope: !372)
!372 = distinct !DILexicalBlock(scope: !353, file: !207, line: 54, column: 30)
!373 = !DILocation(line: 0, scope: !372, isImplicitCode: true)
!374 = distinct !DISubprogram(scope: !195, file: !207, line: 18, type: !196, scopeLine: 18, flags: DIFlagPrototyped, spFlags: DISPFlagDefinition, unit: !90)
!375 = !DILocation(line: 18, column: 41, scope: !374)
!376 = distinct !DISubprogram(scope: !195, file: !207, line: 32, type: !196, scopeLine: 32, flags: DIFlagPrototyped, spFlags: DISPFlagDefinition, unit: !90)
!377 = !DILocation(line: 32, column: 47, scope: !376)
!378 = distinct !DISubprogram(scope: !195, file: !207, line: 28, type: !196, scopeLine: 28, flags: DIFlagPrototyped, spFlags: DISPFlagDefinition, unit: !90)
!379 = !DILocation(line: 28, column: 51, scope: !378)
!380 = distinct !DISubprogram(scope: !195, file: !207, line: 23, type: !196, scopeLine: 23, flags: DIFlagPrototyped, spFlags: DISPFlagDefinition, unit: !90)
!381 = !DILocation(line: 23, column: 41, scope: !380)
!382 = distinct !DISubprogram(scope: !195, file: !207, line: 77, type: !196, scopeLine: 77, flags: DIFlagPrototyped, spFlags: DISPFlagDefinition, unit: !90)
!383 = !{i32 0, %"enum.std.core:Option<Int32>" undef}
!384 = !DILocation(line: 0, scope: !382, isImplicitCode: true)
!385 = !DILocation(line: 78, column: 5, scope: !386)
!386 = distinct !DILexicalBlock(scope: !382, file: !207, line: 78, column: 5)
!387 = !DILocation(line: 0, scope: !386, isImplicitCode: true)
!388 = !DILocation(line: 78, column: 33, scope: !389)
!389 = distinct !DILexicalBlock(scope: !382, file: !207, line: 78, column: 37)
!390 = !DILocation(line: 0, scope: !389, isImplicitCode: true)
!391 = !DILocation(line: 78, column: 5, scope: !382)
!392 = !DILocation(line: 0, scope: !393, isImplicitCode: true)
!393 = distinct !DILexicalBlock(scope: !382, file: !207, line: 78, column: 53)
!394 = distinct !DISubprogram(scope: !195, file: !207, line: 34, type: !196, scopeLine: 34, flags: DIFlagPrototyped, spFlags: DISPFlagDefinition, unit: !90)
!395 = !DILocation(line: 34, column: 50, scope: !394)
!396 = distinct !DISubprogram(scope: !195, file: !207, line: 33, type: !196, scopeLine: 33, flags: DIFlagPrototyped, spFlags: DISPFlagDefinition, unit: !90)
!397 = !DILocation(line: 33, column: 53, scope: !396)
!398 = distinct !DISubprogram(scope: !195, file: !207, line: 36, type: !196, scopeLine: 36, flags: DIFlagPrototyped, spFlags: DISPFlagDefinition, unit: !90)
!399 = !DILocation(line: 36, column: 51, scope: !398)
!400 = distinct !DISubprogram(scope: !195, file: !207, line: 20, type: !196, scopeLine: 20, flags: DIFlagPrototyped, spFlags: DISPFlagDefinition, unit: !90)
!401 = !DILocation(line: 20, column: 42, scope: !400)
!402 = distinct !DISubprogram(scope: !195, file: !207, line: 31, type: !196, scopeLine: 31, flags: DIFlagPrototyped, spFlags: DISPFlagDefinition, unit: !90)
!403 = !DILocation(line: 31, column: 51, scope: !402)
!404 = distinct !DISubprogram(scope: !195, file: !207, line: 83, type: !196, scopeLine: 83, flags: DIFlagPrototyped, spFlags: DISPFlagDefinition, unit: !90)
!405 = !DILocation(line: 0, scope: !404, isImplicitCode: true)
!406 = !DILocation(line: 84, column: 5, scope: !407)
!407 = distinct !DILexicalBlock(scope: !404, file: !207, line: 84, column: 5)
!408 = !DILocation(line: 0, scope: !407, isImplicitCode: true)
!409 = !DILocation(line: 0, scope: !410, isImplicitCode: true)
!410 = distinct !DILexicalBlock(scope: !404, file: !207, line: 84, column: 30)
!411 = !DILocation(line: 84, column: 5, scope: !404)
!412 = !DILocation(line: 0, scope: !413, isImplicitCode: true)
!413 = distinct !DILexicalBlock(scope: !404, file: !207, line: 84, column: 52)
!414 = distinct !DISubprogram(scope: !195, file: !207, line: 37, type: !196, scopeLine: 37, flags: DIFlagPrototyped, spFlags: DISPFlagDefinition, unit: !90)
!415 = !DILocation(line: 37, column: 55, scope: !414)
!416 = distinct !DISubprogram(scope: !195, file: !207, line: 24, type: !196, scopeLine: 24, flags: DIFlagPrototyped, spFlags: DISPFlagDefinition, unit: !90)
!417 = !DILocation(line: 24, column: 48, scope: !416)
!418 = !DILocation(line: 24, column: 42, scope: !416)
!419 = distinct !DISubprogram(scope: !195, file: !207, line: 62, type: !196, scopeLine: 62, flags: DIFlagPrototyped, spFlags: DISPFlagDefinition, unit: !90)
!420 = !DILocation(line: 0, scope: !419, isImplicitCode: true)
!421 = !DILocation(line: 63, scope: !419)
!422 = !DILocation(line: 63, column: 5, scope: !419)
!423 = distinct !DISubprogram(scope: !195, file: !424, line: 476, type: !196, scopeLine: 476, flags: DIFlagPrototyped, spFlags: DISPFlagDefinition, unit: !90)
!424 = !DIFile(filename: "array_common.cj", directory: "std.core")
!425 = !{i32 1, %"record.std.core:Array<T>" undef}
!426 = !DILocation(line: 476, column: 12, scope: !423)
!427 = !DILocation(line: 477, column: 9, scope: !423)
!428 = !DILocation(line: 478, column: 20, scope: !423)
!429 = !{i64 0, i64 -9223372036854775808}
!430 = !DILocation(line: 478, column: 9, scope: !423)
!431 = !DILocation(line: 479, column: 9, scope: !423)
!432 = !DILocation(line: 0, scope: !423, isImplicitCode: true)
!433 = distinct !DISubprogram(scope: !195, file: !424, line: 501, type: !196, scopeLine: 501, flags: DIFlagPrototyped, spFlags: DISPFlagDefinition, unit: !90)
!434 = !DILocation(line: 502, column: 13, scope: !433)
!435 = !DILocation(line: 502, column: 31, scope: !433)
!436 = !DILocation(line: 502, column: 9, scope: !433)
!437 = !DILocation(line: 503, column: 37, scope: !433)
!438 = !DILocation(line: 503, column: 49, scope: !433)
!439 = !DILocation(line: 503, column: 32, scope: !433)
!440 = !DILocation(line: 0, scope: !433, isImplicitCode: true)
!441 = !DILocation(line: 504, column: 13, scope: !433)
!442 = !DILocation(line: 507, column: 20, scope: !433)
!443 = distinct !DISubprogram(scope: !195, file: !444, line: 1758, type: !196, scopeLine: 1758, flags: DIFlagPrototyped, spFlags: DISPFlagDefinition, unit: !90)
!444 = !DIFile(filename: "array.cj", directory: "std.core")
!445 = !{!"AvailableExternallyLinkage"}
!446 = !DILocation(line: 1759, column: 5, scope: !443)
!447 = !DILocation(line: 1759, column: 6, scope: !443)
!448 = !DILocation(line: 1759, column: 37, scope: !443)
!449 = !DILocation(line: 1759, column: 45, scope: !443)
!450 = !DILocation(line: 1759, column: 67, scope: !443)
!451 = !DILocation(line: 1759, column: 79, scope: !443)
!452 = !DILocation(line: 0, scope: !443, isImplicitCode: true)
!453 = distinct !DISubprogram(scope: !195, file: !454, line: 15, type: !196, scopeLine: 15, flags: DIFlagPrototyped, spFlags: DISPFlagDefinition, unit: !90)
!454 = !DIFile(filename: "index_out_of_bounds_exception.cj", directory: "std.core")
!455 = !{i32 1, %"record.std.core:String" undef}
!456 = !DILocation(line: 16, column: 9, scope: !453)
!457 = !DILocation(line: 0, scope: !453, isImplicitCode: true)
!458 = distinct !DISubprogram(scope: !195, file: !424, line: 476, type: !196, scopeLine: 476, flags: DIFlagPrototyped, spFlags: DISPFlagDefinition, unit: !90)
!459 = !DILocation(line: 476, column: 12, scope: !458)
!460 = !DILocation(line: 477, column: 9, scope: !458)
!461 = !DILocation(line: 478, column: 20, scope: !458)
!462 = !DILocation(line: 478, column: 9, scope: !458)
!463 = !DILocation(line: 479, column: 9, scope: !458)
!464 = !DILocation(line: 0, scope: !458, isImplicitCode: true)
!465 = distinct !DISubprogram(scope: !195, file: !424, line: 476, type: !196, scopeLine: 476, flags: DIFlagPrototyped, spFlags: DISPFlagDefinition, unit: !90)
!466 = !DILocation(line: 476, column: 12, scope: !465)
!467 = !DILocation(line: 477, column: 9, scope: !465)
!468 = !DILocation(line: 478, column: 20, scope: !465)
!469 = !DILocation(line: 478, column: 9, scope: !465)
!470 = !DILocation(line: 479, column: 9, scope: !465)
!471 = !DILocation(line: 0, scope: !465, isImplicitCode: true)
!472 = distinct !DISubprogram(scope: !195, file: !473, line: 96, type: !196, scopeLine: 96, flags: DIFlagPrototyped, spFlags: DISPFlagDefinition, unit: !90)
!473 = !DIFile(filename: "range.cj", directory: "std.core")
!474 = !DILocation(line: 96, column: 5, scope: !472)
!475 = !DILocation(line: 97, column: 9, scope: !472)
!476 = !DILocation(line: 98, column: 9, scope: !472)
!477 = !DILocation(line: 100, column: 9, scope: !472)
!478 = !DILocation(line: 101, column: 24, scope: !472)
!479 = !DILocation(line: 101, column: 9, scope: !472)
!480 = !DILocation(line: 0, scope: !472, isImplicitCode: true)
!481 = distinct !DISubprogram(scope: !195, file: !482, line: 1645, type: !196, scopeLine: 1645, flags: DIFlagPrototyped, spFlags: DISPFlagDefinition, unit: !90)
!482 = !DIFile(filename: "comparable.cj", directory: "std.core")
!483 = !{i32 2, %"record.std.core:Array<T>" undef}
!484 = !DILocation(line: 1646, column: 19, scope: !481)
!485 = !DILocation(line: 1646, column: 15, scope: !481)
!486 = !DILocation(line: 0, scope: !481, isImplicitCode: true)
!487 = !DILocation(line: 1647, column: 9, scope: !481)
!488 = !DILocation(line: 1647, column: 5, scope: !481)
!489 = !DILocation(line: 1650, column: 18, scope: !481)
!490 = !DILocation(line: 0, scope: !481)
!491 = !DILocation(line: 1650, column: 5, scope: !492)
!492 = distinct !DILexicalBlock(scope: !493, file: !482, line: 1650, column: 5)
!493 = distinct !DILexicalBlock(scope: !481, file: !482, line: 1650, column: 5)
!494 = !DILocation(line: 0, scope: !492, isImplicitCode: true)
!495 = !DILocation(line: 1650, column: 5, scope: !496)
!496 = distinct !DILexicalBlock(scope: !492, file: !482, line: 1650, column: 5)
!497 = !DILocation(line: 0, scope: !496, isImplicitCode: true)
!498 = !DILocation(line: 1651, column: 13, scope: !499)
!499 = distinct !DILexicalBlock(scope: !500, file: !482, line: 1651, column: 13)
!500 = distinct !DILexicalBlock(scope: !492, file: !482, line: 1651, column: 13)
!501 = !DILocation(line: 1651, column: 9, scope: !499)
!502 = !DILocation(line: 0, scope: !499, isImplicitCode: true)
!503 = distinct !DISubprogram(scope: !195, file: !444, line: 98, type: !196, scopeLine: 98, flags: DIFlagPrototyped, spFlags: DISPFlagDefinition, unit: !90)
!504 = !DILocation(line: 0, scope: !503, isImplicitCode: true)
!505 = !DILocation(line: 99, column: 9, scope: !503)
!506 = !DILocation(line: 100, column: 23, scope: !503)
!507 = !DILocation(line: 100, column: 9, scope: !503)
!508 = !DILocation(line: 101, column: 9, scope: !503)
!509 = distinct !DISubprogram(scope: !195, file: !444, line: 605, type: !196, scopeLine: 605, flags: DIFlagPrototyped, spFlags: DISPFlagDefinition, unit: !90)
!510 = !{i32 1, %"record.std.core:Array<T>" undef, i32 2, %"record.std.core:Range<Int64>" undef}
!511 = !DILocation(line: 606, column: 13, scope: !509)
!512 = !DILocation(line: 606, column: 9, scope: !509)
!513 = !DILocation(line: 607, column: 13, scope: !509)
!514 = !DILocation(line: 610, column: 46, scope: !509)
!515 = !DILocation(line: 0, scope: !509, isImplicitCode: true)
!516 = !DILocation(line: 611, column: 14, scope: !509)
!517 = !DILocation(line: 611, column: 13, scope: !509)
!518 = !DILocation(line: 611, column: 9, scope: !509)
!519 = !DILocation(line: 612, column: 13, scope: !509)
!520 = !DILocation(line: 616, column: 25, scope: !509)
!521 = !DILocation(line: 616, column: 38, scope: !509)
!522 = !DILocation(line: 616, column: 59, scope: !509)
!523 = !DILocation(line: 616, column: 16, scope: !509)
!524 = distinct !DISubprogram(scope: !195, file: !444, line: 1771, type: !196, scopeLine: 1771, flags: DIFlagPrototyped, spFlags: DISPFlagDefinition, unit: !90)
!525 = !DILocation(line: 1772, column: 5, scope: !524)
!526 = !DILocation(line: 1772, column: 6, scope: !524)
!527 = !DILocation(line: 1772, column: 39, scope: !524)
!528 = !DILocation(line: 1772, column: 51, scope: !524)
!529 = !DILocation(line: 0, scope: !524, isImplicitCode: true)
!530 = distinct !DISubprogram(scope: !195, file: !531, line: 15, type: !196, scopeLine: 15, flags: DIFlagPrototyped, spFlags: DISPFlagDefinition, unit: !90)
!531 = !DIFile(filename: "illegal_argument_exception.cj", directory: "std.core")
!532 = !DILocation(line: 16, column: 9, scope: !530)
!533 = !DILocation(line: 0, scope: !530, isImplicitCode: true)
!534 = distinct !DISubprogram(scope: !195, file: !444, line: 666, type: !196, scopeLine: 666, flags: DIFlagPrototyped, spFlags: DISPFlagDefinition, unit: !90)
!535 = !DILocation(line: 0, scope: !534, isImplicitCode: true)
!536 = !DILocation(line: 667, column: 25, scope: !534)
!537 = !DILocation(line: 667, column: 21, scope: !534)
!538 = !DILocation(line: 668, column: 13, scope: !534)
!539 = !DILocation(line: 672, column: 23, scope: !534)
!540 = !DILocation(line: 672, column: 19, scope: !534)
!541 = !DILocation(line: 673, column: 13, scope: !534)
!542 = !DILocation(line: 677, column: 13, scope: !534)
!543 = !DILocation(line: 677, column: 31, scope: !534)
!544 = !DILocation(line: 677, scope: !534)
!545 = !DILocation(line: 677, column: 9, scope: !534)
!546 = !DILocation(line: 678, column: 24, scope: !534)
!547 = !DILocation(line: 678, column: 20, scope: !534)
!548 = !DILocation(line: 678, column: 13, scope: !534)
!549 = !DILocation(line: 684, column: 16, scope: !534)
!550 = !DILocation(line: 675, column: 13, scope: !534)
!551 = distinct !DISubprogram(scope: !195, file: !444, line: 653, type: !196, scopeLine: 653, flags: DIFlagPrototyped, spFlags: DISPFlagDefinition, unit: !90)
!552 = !{i32 0, %"record.std.core:Array<T>" undef}
!553 = !DILocation(line: 0, scope: !551, isImplicitCode: true)
!554 = !DILocation(line: 654, column: 9, scope: !551)
!555 = !DILocation(line: 654, column: 24, scope: !551)
!556 = !DILocation(line: 654, scope: !551)
!557 = !DILocation(line: 654, column: 50, scope: !551)
!558 = !DILocation(line: 654, column: 42, scope: !551)
!559 = distinct !DISubprogram(scope: !195, file: !444, line: 1762, type: !196, scopeLine: 1762, flags: DIFlagPrototyped, spFlags: DISPFlagDefinition, unit: !90)
!560 = !DILocation(line: 1764, column: 5, scope: !559)
!561 = !DILocation(line: 1764, column: 6, scope: !559)
!562 = !DILocation(line: 1764, column: 39, scope: !559)
!563 = !DILocation(line: 1764, column: 37, scope: !559)
!564 = !DILocation(line: 1764, column: 110, scope: !559)
!565 = !DILocation(line: 1764, column: 132, scope: !559)
!566 = !DILocation(line: 1764, column: 144, scope: !559)
!567 = !DILocation(line: 0, scope: !559, isImplicitCode: true)
!568 = distinct !DISubprogram(scope: !444, file: !444, line: 607, type: !196, scopeLine: 607, flags: DIFlagArtificial | DIFlagPrototyped, spFlags: DISPFlagLocalToUnit | DISPFlagDefinition | DISPFlagOptimized, unit: !90)
!569 = !{i32 0, %"record.std.core:Range<Int64>" undef}
!570 = !DILocation(line: 607, column: 13, scope: !568)
!571 = distinct !DISubprogram(scope: !444, file: !444, line: 612, type: !196, scopeLine: 612, flags: DIFlagArtificial | DIFlagPrototyped, spFlags: DISPFlagLocalToUnit | DISPFlagDefinition | DISPFlagOptimized, unit: !90)
!572 = !{i32 0, %"record.std.core:Array<T>" undef, i32 1, %"record.std.core:Range<Int64>" undef}
!573 = !DILocation(line: 612, column: 13, scope: !571)
!574 = distinct !DISubprogram(scope: !195, file: !444, line: 98, type: !196, scopeLine: 98, flags: DIFlagPrototyped, spFlags: DISPFlagDefinition, unit: !90)
!575 = !DILocation(line: 0, scope: !574, isImplicitCode: true)
!576 = !DILocation(line: 99, column: 9, scope: !574)
!577 = !DILocation(line: 100, column: 23, scope: !574)
!578 = !DILocation(line: 100, column: 9, scope: !574)
!579 = !DILocation(line: 101, column: 9, scope: !574)
!580 = distinct !DISubprogram(scope: !195, file: !444, line: 859, type: !196, scopeLine: 859, flags: DIFlagPrototyped, spFlags: DISPFlagDefinition, unit: !90)
!581 = !{i32 1, %"record.std.core:Array<T>" undef, i32 2, %"record.std.core:Array<T>" undef}
!582 = !DILocation(line: 860, column: 13, scope: !580)
!583 = !DILocation(line: 860, column: 9, scope: !580)
!584 = !DILocation(line: 0, scope: !580, isImplicitCode: true)
!585 = !DILocation(line: 863, column: 13, scope: !580)
!586 = !DILocation(line: 863, column: 9, scope: !580)
!587 = !DILocation(line: 864, column: 13, scope: !580)
!588 = !DILocation(line: 866, column: 13, scope: !580)
!589 = !DILocation(line: 866, scope: !580)
!590 = !DILocation(line: 866, column: 9, scope: !580)
!591 = !DILocation(line: 867, column: 13, scope: !580)
!592 = !DILocation(line: 869, column: 25, scope: !580)
!593 = !DILocation(line: 869, column: 13, scope: !580)
!594 = !DILocation(line: 869, column: 9, scope: !580)
!595 = !DILocation(line: 870, column: 13, scope: !580)
!596 = !DILocation(line: 872, column: 25, scope: !580)
!597 = !DILocation(line: 872, column: 13, scope: !580)
!598 = !DILocation(line: 872, column: 9, scope: !580)
!599 = !DILocation(line: 873, column: 13, scope: !580)
!600 = !DILocation(line: 875, column: 23, scope: !580)
!601 = !DILocation(line: 875, column: 13, scope: !580)
!602 = !DILocation(line: 875, scope: !580)
!603 = !DILocation(line: 875, column: 9, scope: !580)
!604 = !DILocation(line: 876, column: 13, scope: !580)
!605 = !DILocation(line: 878, column: 13, scope: !580)
!606 = !DILocation(line: 878, column: 9, scope: !580)
!607 = !DILocation(line: 879, column: 34, scope: !580)
!608 = !DILocation(line: 879, column: 46, scope: !580)
!609 = !DILocation(line: 879, column: 89, scope: !580)
!610 = !DILocation(line: 879, column: 102, scope: !580)
!611 = !DILocation(line: 879, column: 68, scope: !580)
!612 = !DILocation(line: 879, column: 13, scope: !580)
!613 = !DILocation(line: 882, column: 35, scope: !580)
!614 = !DILocation(line: 882, column: 48, scope: !580)
!615 = !DILocation(line: 882, column: 60, scope: !580)
!616 = !DILocation(line: 882, column: 83, scope: !580)
!617 = !DILocation(line: 882, column: 9, scope: !580)
!618 = !DILocation(line: 875, column: 56, scope: !580)
!619 = !DILocation(line: 875, column: 46, scope: !580)
!620 = !DILocation(line: 866, column: 29, scope: !580)
!621 = distinct !DISubprogram(scope: !195, file: !424, line: 77, type: !196, scopeLine: 77, flags: DIFlagPrototyped, spFlags: DISPFlagDefinition, unit: !90)
!622 = !DILocation(line: 78, column: 20, scope: !621)
!623 = !DILocation(line: 0, scope: !621, isImplicitCode: true)
!624 = distinct !DISubprogram(scope: !444, file: !444, line: 864, type: !196, scopeLine: 864, flags: DIFlagArtificial | DIFlagPrototyped, spFlags: DISPFlagLocalToUnit | DISPFlagDefinition | DISPFlagOptimized, unit: !90)
!625 = !DILocation(line: 864, column: 13, scope: !624)
!626 = distinct !DISubprogram(scope: !444, file: !444, line: 867, type: !196, scopeLine: 867, flags: DIFlagArtificial | DIFlagPrototyped, spFlags: DISPFlagLocalToUnit | DISPFlagDefinition | DISPFlagOptimized, unit: !90)
!627 = !DILocation(line: 867, column: 13, scope: !626)
!628 = distinct !DISubprogram(scope: !444, file: !444, line: 870, type: !196, scopeLine: 870, flags: DIFlagArtificial | DIFlagPrototyped, spFlags: DISPFlagLocalToUnit | DISPFlagDefinition | DISPFlagOptimized, unit: !90)
!629 = !DILocation(line: 870, column: 13, scope: !628)
!630 = distinct !DISubprogram(scope: !444, file: !444, line: 873, type: !196, scopeLine: 873, flags: DIFlagArtificial | DIFlagPrototyped, spFlags: DISPFlagLocalToUnit | DISPFlagDefinition | DISPFlagOptimized, unit: !90)
!631 = !DILocation(line: 873, column: 13, scope: !630)
!632 = distinct !DISubprogram(scope: !444, file: !444, line: 876, type: !196, scopeLine: 876, flags: DIFlagArtificial | DIFlagPrototyped, spFlags: DISPFlagLocalToUnit | DISPFlagDefinition | DISPFlagOptimized, unit: !90)
!633 = !{i32 0, %"record.std.core:Array<T>" undef, i32 1, %"record.std.core:Array<T>" undef}
!634 = !DILocation(line: 876, column: 13, scope: !632)
!635 = distinct !DISubprogram(scope: !195, file: !444, line: 98, type: !196, scopeLine: 98, flags: DIFlagPrototyped, spFlags: DISPFlagDefinition, unit: !90)
!636 = !DILocation(line: 0, scope: !635, isImplicitCode: true)
!637 = !DILocation(line: 99, column: 9, scope: !635)
!638 = !DILocation(line: 100, column: 23, scope: !635)
!639 = !DILocation(line: 100, column: 9, scope: !635)
!640 = !DILocation(line: 101, column: 9, scope: !635)
!641 = distinct !DISubprogram(scope: !195, file: !473, line: 24, type: !196, scopeLine: 24, flags: DIFlagPrototyped, spFlags: DISPFlagDefinition, unit: !90)
!642 = !DILocation(line: 0, scope: !641, isImplicitCode: true)
!643 = !DILocation(line: 25, column: 13, scope: !641)
!644 = !DILocation(line: 25, column: 9, scope: !641)
!645 = !DILocation(line: 26, column: 13, scope: !641)
!646 = !DILocation(line: 28, column: 9, scope: !641)
!647 = !DILocation(line: 29, column: 9, scope: !641)
!648 = !DILocation(line: 30, column: 9, scope: !641)
!649 = !DILocation(line: 31, column: 9, scope: !641)
!650 = !DILocation(line: 32, column: 9, scope: !641)
!651 = !DILocation(line: 33, column: 9, scope: !641)
!652 = distinct !DISubprogram(scope: !473, file: !473, line: 26, type: !196, scopeLine: 26, flags: DIFlagArtificial | DIFlagPrototyped, spFlags: DISPFlagLocalToUnit | DISPFlagDefinition | DISPFlagOptimized, unit: !90)
!653 = !DILocation(line: 26, column: 13, scope: !652)
!654 = distinct !DISubprogram(scope: !195, file: !473, line: 41, type: !196, scopeLine: 41, flags: DIFlagPrototyped, spFlags: DISPFlagDefinition, unit: !90)
!655 = !DILocation(line: 0, scope: !654, isImplicitCode: true)
!656 = !DILocation(line: 42, column: 13, scope: !654)
!657 = !DILocation(line: 42, column: 9, scope: !654)
!658 = !DILocation(line: 43, column: 17, scope: !654)
!659 = !DILocation(line: 43, column: 13, scope: !654)
!660 = !DILocation(line: 44, column: 24, scope: !654)
!661 = !DILocation(line: 44, column: 32, scope: !654)
!662 = !DILocation(line: 46, column: 20, scope: !654)
!663 = !DILocation(line: 46, column: 28, scope: !654)
!664 = !DILocation(line: 48, column: 17, scope: !654)
!665 = !DILocation(line: 48, column: 13, scope: !654)
!666 = !DILocation(line: 49, column: 24, scope: !654)
!667 = !DILocation(line: 49, column: 33, scope: !654)
!668 = !DILocation(line: 51, column: 20, scope: !654)
!669 = !DILocation(line: 51, column: 29, scope: !654)
!670 = distinct !DISubprogram(scope: !195, file: !671, line: 52, type: !196, scopeLine: 52, flags: DIFlagPrototyped, spFlags: DISPFlagDefinition, unit: !90)
!671 = !DIFile(filename: "iterator.cj", directory: "std.core")
!672 = !DILocation(line: 52, column: 12, scope: !670)
!673 = !DILocation(line: 0, scope: !670, isImplicitCode: true)
!674 = distinct !DISubprogram(scope: !195, file: !671, line: 52, type: !196, scopeLine: 52, flags: DIFlagPrototyped, spFlags: DISPFlagDefinition, unit: !90)
!675 = !DILocation(line: 52, column: 12, scope: !674)
!676 = !DILocation(line: 0, scope: !674, isImplicitCode: true)
!677 = distinct !DISubprogram(scope: !195, file: !671, line: 52, type: !196, scopeLine: 52, flags: DIFlagPrototyped, spFlags: DISPFlagDefinition, unit: !90)
!678 = !DILocation(line: 52, column: 12, scope: !677)
!679 = !DILocation(line: 0, scope: !677, isImplicitCode: true)
!680 = distinct !DISubprogram(scope: !195, file: !424, line: 77, type: !196, scopeLine: 77, flags: DIFlagPrototyped, spFlags: DISPFlagDefinition, unit: !90)
!681 = !DILocation(line: 78, column: 20, scope: !680)
!682 = !DILocation(line: 0, scope: !680, isImplicitCode: true)
!683 = !{i32 2, %"record.std.core:String" undef}
