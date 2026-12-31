; ModuleID = '0-tv'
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

cache.done:                                       ; preds = %normalDest, %cache.check.ready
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
  %alloca = alloca i32, align 4
  br label %bb0

bb0:                                              ; preds = %allocas
  %sextortrunc = sext i8 %x to i32, !dbg !208
  store i32 %sextortrunc, ptr %alloca, align 4
  %0 = load i32, ptr %alloca, align 4, !dbg !208
  ret i32 %0, !dbg !208
}

define noundef i64 @_CN2tv11reinterpretHm(i64 noundef %x) #12 gc "cangjie" personality ptr @"__cj_personality_v0$" !dbg !209 !ReflectionFunc !97 {
allocas:
  %alloca = alloca i64, align 8
  br label %bb0

bb0:                                              ; preds = %allocas
  store i64 %x, ptr %alloca, align 8
  %0 = load i64, ptr %alloca, align 8, !dbg !210
  ret i64 %0, !dbg !210
}

define noundef i32 @_CN2tv3tagHRNY_4TreeE(ptr noalias readonly captures(none) %x) #12 gc "cangjie" personality ptr @"__cj_personality_v0$" !dbg !211 !cj.param.layouts !212 !ReflectionFunc !100 {
allocas:
  %alloca = alloca i32, align 4
  br label %bb0

bb0:                                              ; preds = %allocas
  %field = getelementptr inbounds nuw %"record.tv:Tree", ptr %x, i32 0, i32 0, !dbg !213
  %0 = load i32, ptr %field, align 1, !dbg !213
  store i32 %0, ptr %alloca, align 4
  %1 = load i32, ptr %alloca, align 4, !dbg !213
  ret i32 %1, !dbg !213
}

define noundef i32 @_CN2tv3tupHT2_aliE(ptr noalias %x) #12 gc "cangjie" personality ptr @"__cj_personality_v0$" !dbg !214 !cj.param.layouts !215 !ReflectionFunc !103 {
allocas:
  %alloca = alloca i32, align 4
  br label %bb0

bb0:                                              ; preds = %allocas
  %field = getelementptr inbounds nuw %"Tuple<Int8,Int64,Int32>", ptr %x, i32 0, i32 2, !dbg !216
  %0 = load i32, ptr %field, align 1, !dbg !216
  store i32 %0, ptr %alloca, align 4
  %1 = load i32, ptr %alloca, align 4, !dbg !216
  ret i32 %1, !dbg !216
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

define noundef i16 @_CN2tv4deepHRNY_4TreeE(ptr noalias readonly captures(none) %x) #12 gc "cangjie" personality ptr @"__cj_personality_v0$" !dbg !227 !cj.param.layouts !212 !ReflectionFunc !106 {
allocas:
  %alloca = alloca i16, align 2
  br label %bb0

bb0:                                              ; preds = %allocas
  %field = getelementptr inbounds nuw %"record.tv:Tree", ptr %x, i32 0, i32 1, !dbg !228
  %field1 = getelementptr inbounds nuw %"record.tv:Leaf", ptr %field, i32 0, i32 2, !dbg !228
  %0 = load i16, ptr %field1, align 1, !dbg !228
  store i16 %0, ptr %alloca, align 2
  %1 = load i16, ptr %alloca, align 2, !dbg !228
  ret i16 %1, !dbg !228
}

define noundef i16 @_CN2tv4lastHRNY_4LeafE(ptr noalias readonly captures(none) %x) #12 gc "cangjie" personality ptr @"__cj_personality_v0$" !dbg !229 !cj.param.layouts !230 !ReflectionFunc !107 {
allocas:
  %alloca = alloca i16, align 2
  br label %bb0

bb0:                                              ; preds = %allocas
  %field = getelementptr inbounds nuw %"record.tv:Leaf", ptr %x, i32 0, i32 2, !dbg !231
  %0 = load i16, ptr %field, align 1, !dbg !231
  store i16 %0, ptr %alloca, align 2
  %1 = load i16, ptr %alloca, align 2, !dbg !231
  ret i16 %1, !dbg !231
}

; Function Attrs: inlinehint
define noundef i64 @_CN2tv4leftHll(i64 noundef %x, i64 noundef %y) #14 gc "cangjie" personality ptr @"__cj_personality_v0$" !dbg !232 !ReflectionFunc !110 {
allocas:
  %alloca = alloca i64, align 8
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
  store i64 %shl, ptr %alloca, align 8
  %0 = load i64, ptr %alloca, align 8, !dbg !233
  ret i64 %0, !dbg !233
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
  %alloca = alloca i1, align 1
  br label %bb0

bb0:                                              ; preds = %allocas
  %LT = icmp slt i32 %x, %y, !dbg !237
  store i1 %LT, ptr %alloca, align 1
  %0 = load i1, ptr %alloca, align 1, !dbg !237
  ret i1 %0, !dbg !237
}

define noundef i32 @_CN2tv4manyHl(i64 noundef %x) #12 gc "cangjie" personality ptr @"__cj_personality_v0$" !dbg !238 !ReflectionFunc !118 {
allocas:
  %alloca = alloca i32, align 4
  %alloca1 = alloca i32, align 4
  br label %bb0

bb0:                                              ; preds = %allocas
  switch i64 %x, label %bb6 [
    i64 0, label %bb3
    i64 1, label %bb4
    i64 2, label %bb5
  ], !dbg !239

bb6:                                              ; preds = %bb0
  store i32 42, ptr %alloca1, align 4, !dbg !240
  br label %bb2, !dbg !242

bb2:                                              ; preds = %bb5, %bb4, %bb3, %bb6
  %0 = load i32, ptr %alloca1, align 4, !dbg !242
  store i32 %0, ptr %alloca, align 4
  %1 = load i32, ptr %alloca, align 4, !dbg !239
  ret i32 %1, !dbg !239

bb3:                                              ; preds = %bb0
  store i32 90, ptr %alloca1, align 4, !dbg !243
  br label %bb2, !dbg !245

bb4:                                              ; preds = %bb0
  store i32 87, ptr %alloca1, align 4, !dbg !246
  br label %bb2, !dbg !248

bb5:                                              ; preds = %bb0
  store i32 13, ptr %alloca1, align 4, !dbg !249
  br label %bb2, !dbg !251
}

define noundef i64 @_CN2tv4pairHT1_llE(ptr noalias %x) #12 gc "cangjie" personality ptr @"__cj_personality_v0$" !dbg !252 !cj.param.layouts !253 !ReflectionFunc !120 {
allocas:
  %alloca = alloca i64, align 8
  br label %bb0

bb0:                                              ; preds = %allocas
  %field = getelementptr inbounds nuw %"Tuple<Int64,Int64>", ptr %x, i32 0, i32 0, !dbg !254
  %0 = load i64, ptr %field, align 1, !dbg !254
  %field1 = getelementptr inbounds nuw %"Tuple<Int64,Int64>", ptr %x, i32 0, i32 1, !dbg !255
  %1 = load i64, ptr %field1, align 1, !dbg !255
  %Sub = sub i64 %0, %1, !dbg !254
  store i64 %Sub, ptr %alloca, align 8
  %2 = load i64, ptr %alloca, align 8, !dbg !254
  ret i64 %2, !dbg !254
}

define noundef i64 @_CN2tv4pickHmmm(i64 noundef %x, i64 noundef %y, i64 noundef %z) #12 gc "cangjie" personality ptr @"__cj_personality_v0$" !dbg !256 !ReflectionFunc !123 {
allocas:
  %alloca = alloca i64, align 8
  %alloca1 = alloca i64, align 8
  %alloca2 = alloca i64, align 8
  %alloca4 = alloca i64, align 8
  br label %bb0

bb0:                                              ; preds = %allocas
  %GE = icmp uge i64 %x, %y, !dbg !257
  br i1 %GE, label %bb3, label %bb7, !dbg !258

bb3:                                              ; preds = %bb0
  %GE3 = icmp uge i64 %x, %z, !dbg !259
  br i1 %GE3, label %bb5, label %bb6, !dbg !260

bb5:                                              ; preds = %bb3
  store i64 %x, ptr %alloca2, align 8, !dbg !260
  br label %bb4, !dbg !261

bb4:                                              ; preds = %bb6, %bb5
  %0 = load i64, ptr %alloca2, align 8, !dbg !260
  store i64 %0, ptr %alloca1, align 8, !dbg !258
  br label %bb2, !dbg !261

bb2:                                              ; preds = %bb8, %bb4
  %1 = load i64, ptr %alloca1, align 8, !dbg !258
  store i64 %1, ptr %alloca, align 8
  %2 = load i64, ptr %alloca, align 8, !dbg !258
  ret i64 %2, !dbg !258

bb6:                                              ; preds = %bb3
  store i64 %z, ptr %alloca2, align 8, !dbg !260
  br label %bb4, !dbg !261

bb7:                                              ; preds = %bb0
  %GT = icmp ugt i64 %y, %z, !dbg !262
  br i1 %GT, label %bb9, label %bb10, !dbg !263

bb9:                                              ; preds = %bb7
  store i64 %y, ptr %alloca4, align 8, !dbg !263
  br label %bb8, !dbg !261

bb8:                                              ; preds = %bb10, %bb9
  %3 = load i64, ptr %alloca4, align 8, !dbg !263
  store i64 %3, ptr %alloca1, align 8, !dbg !258
  br label %bb2, !dbg !261

bb10:                                             ; preds = %bb7
  store i64 %z, ptr %alloca4, align 8, !dbg !263
  br label %bb8, !dbg !261
}

define noundef i64 @_CN2tv4wideHa(i8 noundef %x) #12 gc "cangjie" personality ptr @"__cj_personality_v0$" !dbg !264 !ReflectionFunc !127 {
allocas:
  %alloca = alloca i64, align 8
  br label %bb0

bb0:                                              ; preds = %allocas
  %sextortrunc = sext i8 %x to i64, !dbg !265
  store i64 %sextortrunc, ptr %alloca, align 8
  %0 = load i64, ptr %alloca, align 8, !dbg !265
  ret i64 %0, !dbg !265
}

define noundef i1 @_CN2tv5aboveHaa(i8 noundef %x, i8 noundef %y) #12 gc "cangjie" personality ptr @"__cj_personality_v0$" !dbg !266 !ReflectionFunc !128 {
allocas:
  %alloca = alloca i1, align 1
  br label %bb0

bb0:                                              ; preds = %allocas
  %GT = icmp sgt i8 %x, %y, !dbg !267
  store i1 %GT, ptr %alloca, align 1
  %0 = load i1, ptr %alloca, align 1, !dbg !267
  ret i1 %0, !dbg !267
}

define noundef i16 @_CN2tv5clampHs(i16 noundef %x) #12 gc "cangjie" personality ptr @"__cj_personality_v0$" !dbg !268 !ReflectionFunc !131 {
allocas:
  %alloca = alloca i16, align 2
  %alloca1 = alloca i16, align 2
  %alloca2 = alloca i16, align 2
  br label %bb0

bb0:                                              ; preds = %allocas
  %LT = icmp slt i16 %x, -5, !dbg !269
  br i1 %LT, label %bb3, label %bb4, !dbg !270

bb3:                                              ; preds = %bb0
  store i16 -5, ptr %alloca1, align 2, !dbg !270
  br label %bb2, !dbg !271

bb2:                                              ; preds = %bb5, %bb3
  %0 = load i16, ptr %alloca1, align 2, !dbg !270
  store i16 %0, ptr %alloca, align 2
  %1 = load i16, ptr %alloca, align 2, !dbg !270
  ret i16 %1, !dbg !270

bb4:                                              ; preds = %bb0
  %GT = icmp sgt i16 %x, 12, !dbg !272
  br i1 %GT, label %bb6, label %bb7, !dbg !273

bb6:                                              ; preds = %bb4
  store i16 12, ptr %alloca2, align 2, !dbg !273
  br label %bb5, !dbg !271

bb5:                                              ; preds = %bb7, %bb6
  %2 = load i16, ptr %alloca2, align 2, !dbg !273
  store i16 %2, ptr %alloca1, align 2, !dbg !270
  br label %bb2, !dbg !271

bb7:                                              ; preds = %bb4
  store i16 %x, ptr %alloca2, align 2, !dbg !273
  br label %bb5, !dbg !271
}

define noundef i32 @_CN2tv5colorHNNY_5ColorE(i32 noundef %x) #12 gc "cangjie" personality ptr @"__cj_personality_v0$" !dbg !274 !ReflectionFunc !134 {
allocas:
  %alloca = alloca i32, align 4
  %alloca1 = alloca i32, align 4
  br label %bb0

bb0:                                              ; preds = %allocas
  switch i32 %x, label %bb7 [
    i32 0, label %bb3
    i32 1, label %bb4
    i32 2, label %bb5
    i32 3, label %bb6
  ], !dbg !275

bb7:                                              ; preds = %bb0
  %0 = load i32, ptr %alloca, align 4, !dbg !276
  ret i32 %0, !dbg !276

bb3:                                              ; preds = %bb0
  store i32 12, ptr %alloca1, align 4, !dbg !277
  br label %bb2, !dbg !279

bb2:                                              ; preds = %bb6, %bb5, %bb4, %bb3
  %1 = load i32, ptr %alloca1, align 4, !dbg !279
  store i32 %1, ptr %alloca, align 4
  %2 = load i32, ptr %alloca, align 4, !dbg !275
  ret i32 %2, !dbg !275

bb4:                                              ; preds = %bb0
  store i32 13, ptr %alloca1, align 4, !dbg !280
  br label %bb2, !dbg !282

bb5:                                              ; preds = %bb0
  store i32 14, ptr %alloca1, align 4, !dbg !283
  br label %bb2, !dbg !285

bb6:                                              ; preds = %bb0
  store i32 11, ptr %alloca1, align 4, !dbg !286
  br label %bb2, !dbg !288
}

define noundef i32 @_CN2tv5comboHii(i32 noundef %x, i32 noundef %y) #12 gc "cangjie" personality ptr @"__cj_personality_v0$" !dbg !289 !ReflectionFunc !137 {
allocas:
  %alloca = alloca i32, align 4
  br label %bb0

bb0:                                              ; preds = %allocas
  %and = and i32 %x, %y, !dbg !290
  %or = or i32 %x, %y, !dbg !291
  %xor = xor i32 %and, %or, !dbg !292
  store i32 %xor, ptr %alloca, align 4
  %0 = load i32, ptr %alloca, align 4, !dbg !292
  ret i32 %0, !dbg !292
}

define noundef i64 @_CN2tv5fieldHRNY_4LeafE(ptr noalias readonly captures(none) %x) #12 gc "cangjie" personality ptr @"__cj_personality_v0$" !dbg !293 !cj.param.layouts !230 !ReflectionFunc !138 {
allocas:
  %alloca = alloca i64, align 8
  br label %bb0

bb0:                                              ; preds = %allocas
  %field = getelementptr inbounds nuw %"record.tv:Leaf", ptr %x, i32 0, i32 1, !dbg !294
  %0 = load i64, ptr %field, align 1, !dbg !294
  store i64 %0, ptr %alloca, align 8
  %1 = load i64, ptr %alloca, align 8, !dbg !294
  ret i64 %1, !dbg !294
}

define noundef i8 @_CN2tv5firstHRNY_4LeafE(ptr noalias readonly captures(none) %x) #12 gc "cangjie" personality ptr @"__cj_personality_v0$" !dbg !295 !cj.param.layouts !230 !ReflectionFunc !139 {
allocas:
  %alloca = alloca i8, align 1
  br label %bb0

bb0:                                              ; preds = %allocas
  %field = getelementptr inbounds nuw %"record.tv:Leaf", ptr %x, i32 0, i32 0, !dbg !296
  %0 = load i8, ptr %field, align 1, !dbg !296
  store i8 %0, ptr %alloca, align 1
  %1 = load i8, ptr %alloca, align 1, !dbg !296
  ret i8 %1, !dbg !296
}

; Function Attrs: inlinehint
define noundef i32 @_CN2tv5leftUHjh(i32 noundef %x, i8 noundef %y) #14 gc "cangjie" personality ptr @"__cj_personality_v0$" !dbg !297 !ReflectionFunc !140 {
allocas:
  %alloca = alloca i32, align 4
  br label %bb0

bb0:                                              ; preds = %allocas
  %shift.range.check = icmp uge i8 %y, 32, !dbg !298
  br i1 %shift.range.check, label %shift.overshift, label %shift.ok, !dbg !298, !prof !234

shift.overshift:                                  ; preds = %bb0
  %shift.negative.check = icmp slt i8 %y, 0, !dbg !298
  br i1 %shift.negative.check, label %shift.negative, label %shift.too.large, !dbg !298

shift.negative:                                   ; preds = %shift.overshift
  call void @"rt$CreateArithmeticException_msg.cold.$const_cjstring.2TIc0INYn5u"(), !dbg !298
  unreachable, !dbg !298

shift.too.large:                                  ; preds = %shift.overshift
  call void @"rt$CreateArithmeticException_msg.cold.$const_cjstring.fN0Mi1RbuMl"(), !dbg !298
  unreachable, !dbg !298

shift.ok:                                         ; preds = %bb0
  %zext = zext i8 %y to i32, !dbg !298
  %shl = shl i32 %x, %zext, !dbg !298
  store i32 %shl, ptr %alloca, align 4
  %0 = load i32, ptr %alloca, align 4, !dbg !298
  ret i32 %0, !dbg !298
}

define noundef i1 @_CN2tv5lessUHjj(i32 noundef %x, i32 noundef %y) #12 gc "cangjie" personality ptr @"__cj_personality_v0$" !dbg !299 !ReflectionFunc !144 {
allocas:
  %alloca = alloca i1, align 1
  br label %bb0

bb0:                                              ; preds = %allocas
  %LT = icmp ult i32 %x, %y, !dbg !300
  store i1 %LT, ptr %alloca, align 1
  %0 = load i1, ptr %alloca, align 1, !dbg !300
  ret i1 %0, !dbg !300
}

; Function Attrs: inlinehint
define noundef i32 @_CN2tv5rightHia(i32 noundef %x, i8 noundef %y) #14 gc "cangjie" personality ptr @"__cj_personality_v0$" !dbg !301 !ReflectionFunc !147 {
allocas:
  %alloca = alloca i32, align 4
  br label %bb0

bb0:                                              ; preds = %allocas
  %shift.range.check = icmp uge i8 %y, 32, !dbg !302
  br i1 %shift.range.check, label %shift.overshift, label %shift.ok, !dbg !302, !prof !234

shift.overshift:                                  ; preds = %bb0
  %shift.negative.check = icmp slt i8 %y, 0, !dbg !302
  br i1 %shift.negative.check, label %shift.negative, label %shift.too.large, !dbg !302

shift.negative:                                   ; preds = %shift.overshift
  call void @"rt$CreateArithmeticException_msg.cold.$const_cjstring.2TIc0INYn5u"(), !dbg !302
  unreachable, !dbg !302

shift.too.large:                                  ; preds = %shift.overshift
  call void @"rt$CreateArithmeticException_msg.cold.$const_cjstring.fN0Mi1RbuMl"(), !dbg !302
  unreachable, !dbg !302

shift.ok:                                         ; preds = %bb0
  %sext = sext i8 %y to i32, !dbg !302
  %ashr = ashr i32 %x, %sext, !dbg !302
  store i32 %ashr, ptr %alloca, align 4
  %0 = load i32, ptr %alloca, align 4, !dbg !302
  ret i32 %0, !dbg !302
}

define noundef i64 @_CN2tv5tokenHNNY_5TokenE(ptr noalias %x) #12 gc "cangjie" personality ptr @"__cj_personality_v0$" !dbg !303 !ReflectionFunc !149 {
allocas:
  %alloca = alloca i64, align 8
  %alloca1 = alloca i64, align 8
  br label %bb0

bb0:                                              ; preds = %allocas
  %0 = load i32, ptr %x, align 1, !dbg !304, !range !305
  %Equal = icmp eq i32 %0, 0, !dbg !306
  br i1 %Equal, label %bb4, label %bb3, !dbg !308

bb4:                                              ; preds = %bb0
  store i64 99, ptr %alloca1, align 8, !dbg !309
  br label %bb2, !dbg !311

bb2:                                              ; preds = %bb14, %bb7, %bb9, %bb4
  %1 = load i64, ptr %alloca1, align 8, !dbg !311
  store i64 %1, ptr %alloca, align 8
  %2 = load i64, ptr %alloca, align 8, !dbg !312
  ret i64 %2, !dbg !312

bb3:                                              ; preds = %bb0
  %3 = load i32, ptr %x, align 1, !dbg !304, !range !305
  %Equal2 = icmp eq i32 %3, 1, !dbg !306
  br i1 %Equal2, label %bb9, label %bb7, !dbg !308

bb9:                                              ; preds = %bb3
  %enum.field.ptr = getelementptr inbounds i8, ptr %x, i32 4, !dbg !304
  %4 = load i64, ptr %enum.field.ptr, align 1, !dbg !304
  store i64 %4, ptr %alloca1, align 8, !dbg !313
  br label %bb2, !dbg !315

bb7:                                              ; preds = %bb3
  %5 = load i32, ptr %x, align 1, !dbg !315, !range !305
  %Equal3 = icmp eq i32 %5, 2, !dbg !306
  br i1 %Equal3, label %bb14, label %bb2, !dbg !308

bb14:                                             ; preds = %bb7
  %enum.field.ptr4 = getelementptr inbounds i8, ptr %x, i32 4, !dbg !304
  %6 = load i16, ptr %enum.field.ptr4, align 1, !dbg !304
  %sextortrunc = sext i16 %6 to i64, !dbg !316
  store i64 %sextortrunc, ptr %alloca1, align 8, !dbg !316
  br label %bb2, !dbg !318
}

define noundef i32 @_CN2tv6affineHjj(i32 noundef %x, i32 noundef %y) #12 gc "cangjie" personality ptr @"__cj_personality_v0$" !dbg !319 !ReflectionFunc !152 {
allocas:
  %alloca = alloca i32, align 4
  br label %bb0

bb0:                                              ; preds = %allocas
  %Mul = mul i32 %x, 17, !dbg !320
  %Add = add i32 %Mul, %y, !dbg !320
  %Sub = sub i32 %Add, 5, !dbg !320
  store i32 %Sub, ptr %alloca, align 4
  %0 = load i32, ptr %alloca, align 4, !dbg !320
  ret i32 %0, !dbg !320
}

define noundef i1 @_CN2tv6atMostHll(i64 noundef %x, i64 noundef %y) #12 gc "cangjie" personality ptr @"__cj_personality_v0$" !dbg !321 !ReflectionFunc !153 {
allocas:
  %alloca = alloca i1, align 1
  br label %bb0

bb0:                                              ; preds = %allocas
  %LE = icmp sle i64 %x, %y, !dbg !322
  store i1 %LE, ptr %alloca, align 1
  %0 = load i1, ptr %alloca, align 1, !dbg !322
  ret i1 %0, !dbg !322
}

define noundef i32 @_CN2tv6chooseHii(i32 noundef %x, i32 noundef %y) #12 gc "cangjie" personality ptr @"__cj_personality_v0$" !dbg !323 !ReflectionFunc !154 {
allocas:
  %alloca = alloca i32, align 4
  %alloca1 = alloca i32, align 4
  br label %bb0

bb0:                                              ; preds = %allocas
  %LT = icmp slt i32 %x, %y, !dbg !324
  br i1 %LT, label %bb3, label %bb4, !dbg !325

bb3:                                              ; preds = %bb0
  %Add = add i32 %x, %y, !dbg !326
  store i32 %Add, ptr %alloca1, align 4, !dbg !325
  br label %bb2, !dbg !327

bb2:                                              ; preds = %bb4, %bb3
  %0 = load i32, ptr %alloca1, align 4, !dbg !325
  store i32 %0, ptr %alloca, align 4
  %1 = load i32, ptr %alloca, align 4, !dbg !325
  ret i32 %1, !dbg !325

bb4:                                              ; preds = %bb0
  %Sub = sub i32 %x, %y, !dbg !328
  store i32 %Sub, ptr %alloca1, align 4, !dbg !325
  br label %bb2, !dbg !327
}

define noundef i64 @_CN2tv6deeperHRNY_4TreeE(ptr noalias readonly captures(none) %x) #12 gc "cangjie" personality ptr @"__cj_personality_v0$" !dbg !329 !cj.param.layouts !212 !ReflectionFunc !155 {
allocas:
  %alloca = alloca i64, align 8
  br label %bb0

bb0:                                              ; preds = %allocas
  %field = getelementptr inbounds nuw %"record.tv:Tree", ptr %x, i32 0, i32 1, !dbg !330
  %field1 = getelementptr inbounds nuw %"record.tv:Leaf", ptr %field, i32 0, i32 1, !dbg !330
  %0 = load i64, ptr %field1, align 1, !dbg !330
  store i64 %0, ptr %alloca, align 8
  %1 = load i64, ptr %alloca, align 8, !dbg !330
  ret i64 %1, !dbg !330
}

define noundef i1 @_CN2tv6equalUHtt(i16 noundef %x, i16 noundef %y) #12 gc "cangjie" personality ptr @"__cj_personality_v0$" !dbg !331 !ReflectionFunc !156 {
allocas:
  %alloca = alloca i1, align 1
  br label %bb0

bb0:                                              ; preds = %allocas
  %Equal = icmp eq i16 %x, %y, !dbg !332
  store i1 %Equal, ptr %alloca, align 1
  %0 = load i1, ptr %alloca, align 1, !dbg !332
  ret i1 %0, !dbg !332
}

define noundef i8 @_CN2tv6narrowHl(i64 noundef %x) #12 gc "cangjie" personality ptr @"__cj_personality_v0$" !dbg !333 !ReflectionFunc !160 {
allocas:
  %alloca = alloca i8, align 1
  br label %bb0

bb0:                                              ; preds = %allocas
  %sextortrunc = trunc i64 %x to i8, !dbg !334
  store i8 %sextortrunc, ptr %alloca, align 1
  %0 = load i8, ptr %alloca, align 1, !dbg !334
  ret i8 %0, !dbg !334
}

define noundef i32 @_CN2tv6nestedHT2_aT1_siElE(ptr noalias %x) #12 gc "cangjie" personality ptr @"__cj_personality_v0$" !dbg !335 !cj.param.layouts !336 !ReflectionFunc !161 {
allocas:
  %alloca = alloca i32, align 4
  br label %bb0

bb0:                                              ; preds = %allocas
  %field = getelementptr inbounds nuw %"Tuple<Int8,Tuple<Int16,Int32>,Int64>", ptr %x, i32 0, i32 1, !dbg !337
  %field1 = getelementptr inbounds nuw %"Tuple<Int16,Int32>", ptr %field, i32 0, i32 1, !dbg !337
  %0 = load i32, ptr %field1, align 1, !dbg !337
  store i32 %0, ptr %alloca, align 4
  %1 = load i32, ptr %alloca, align 4, !dbg !337
  ret i32 %1, !dbg !337
}

define noundef i64 @_CN2tv6optIntHNNat6OptionIlE(ptr noalias %x) #12 gc "cangjie" personality ptr @"__cj_personality_v0$" !dbg !338 !cj.param.layouts !339 !ReflectionFunc !164 {
allocas:
  %alloca = alloca i64, align 8
  %alloca1 = alloca i64, align 8
  br label %bb0

bb0:                                              ; preds = %allocas
  %0 = getelementptr inbounds nuw %"enum.std.core:Option<Int64>", ptr %x, i32 0, i32 0, !dbg !340
  %1 = load i1, ptr %0, align 1, !dbg !340
  %Equal = icmp eq i1 %1, false, !dbg !341
  br i1 %Equal, label %bb5, label %bb3, !dbg !343

bb5:                                              ; preds = %bb0
  %2 = getelementptr inbounds nuw %"enum.std.core:Option<Int64>", ptr %x, i32 0, i32 1, !dbg !340
  %3 = load i64, ptr %2, align 1, !dbg !340
  store i64 %3, ptr %alloca1, align 8, !dbg !344
  br label %bb2, !dbg !346

bb2:                                              ; preds = %bb9, %bb3, %bb5
  %4 = load i64, ptr %alloca1, align 8, !dbg !346
  store i64 %4, ptr %alloca, align 8
  %5 = load i64, ptr %alloca, align 8, !dbg !347
  ret i64 %5, !dbg !347

bb3:                                              ; preds = %bb0
  %6 = getelementptr inbounds nuw %"enum.std.core:Option<Int64>", ptr %x, i32 0, i32 0, !dbg !340
  %7 = load i1, ptr %6, align 1, !dbg !340
  %Equal2 = icmp eq i1 %7, true, !dbg !341
  br i1 %Equal2, label %bb9, label %bb2, !dbg !343

bb9:                                              ; preds = %bb3
  store i64 -7, ptr %alloca1, align 8, !dbg !348
  br label %bb2, !dbg !350
}

define noundef i32 @_CN2tv6optRefHNNat6OptionICNat6ObjectEE(ptr addrspace(1) %x) #12 gc "cangjie" personality ptr @"__cj_personality_v0$" !dbg !351 !ReflectionFunc !167 {
allocas:
  %alloca = alloca i32, align 4
  %alloca1 = alloca i32, align 4
  br label %bb0

bb0:                                              ; preds = %allocas
  %0 = icmp eq ptr addrspace(1) %x, null, !dbg !352
  %Equal = icmp eq i1 %0, false, !dbg !353
  br i1 %Equal, label %bb5, label %bb3, !dbg !355

bb5:                                              ; preds = %bb0
  store i32 33, ptr %alloca1, align 4, !dbg !356
  br label %bb2, !dbg !358

bb2:                                              ; preds = %bb9, %bb3, %bb5
  %1 = load i32, ptr %alloca1, align 4, !dbg !358
  store i32 %1, ptr %alloca, align 4
  %2 = load i32, ptr %alloca, align 4, !dbg !359
  ret i32 %2, !dbg !359

bb3:                                              ; preds = %bb0
  %3 = icmp eq ptr addrspace(1) %x, null, !dbg !352
  %Equal2 = icmp eq i1 %3, true, !dbg !353
  br i1 %Equal2, label %bb9, label %bb2, !dbg !355

bb9:                                              ; preds = %bb3
  store i32 -7, ptr %alloca1, align 4, !dbg !360
  br label %bb2, !dbg !362
}

; Function Attrs: inlinehint
define noundef i16 @_CN2tv6rightUHtl(i16 noundef %x, i64 noundef %y) #14 gc "cangjie" personality ptr @"__cj_personality_v0$" !dbg !363 !ReflectionFunc !170 {
allocas:
  %alloca = alloca i16, align 2
  br label %bb0

bb0:                                              ; preds = %allocas
  %shift.range.check = icmp uge i64 %y, 16, !dbg !364
  br i1 %shift.range.check, label %shift.overshift, label %shift.ok, !dbg !364, !prof !234

shift.overshift:                                  ; preds = %bb0
  %shift.negative.check = icmp slt i64 %y, 0, !dbg !364
  br i1 %shift.negative.check, label %shift.negative, label %shift.too.large, !dbg !364

shift.negative:                                   ; preds = %shift.overshift
  call void @"rt$CreateArithmeticException_msg.cold.$const_cjstring.2TIc0INYn5u"(), !dbg !364
  unreachable, !dbg !364

shift.too.large:                                  ; preds = %shift.overshift
  call void @"rt$CreateArithmeticException_msg.cold.$const_cjstring.fN0Mi1RbuMl"(), !dbg !364
  unreachable, !dbg !364

shift.ok:                                         ; preds = %bb0
  %trunc = trunc i64 %y to i16, !dbg !364
  %lshr = lshr i16 %x, %trunc, !dbg !364
  store i16 %lshr, ptr %alloca, align 2
  %0 = load i16, ptr %alloca, align 2, !dbg !364
  ret i16 %0, !dbg !364
}

define noundef i32 @_CN2tv6sparseHi(i32 noundef %x) #12 gc "cangjie" personality ptr @"__cj_personality_v0$" !dbg !365 !ReflectionFunc !172 {
allocas:
  %alloca = alloca i32, align 4
  %alloca1 = alloca i32, align 4
  br label %bb0

bb0:                                              ; preds = %allocas
  %sextortrunc = sext i32 %x to i64, !dbg !366
  switch i64 %sextortrunc, label %bb8 [
    i64 5, label %bb4
    i64 9, label %bb5
    i64 11, label %bb6
    i64 19, label %bb7
    i64 -3, label %bb3
  ], !dbg !367

bb8:                                              ; preds = %bb0
  store i32 %x, ptr %alloca1, align 4, !dbg !368
  br label %bb2, !dbg !370

bb2:                                              ; preds = %bb3, %bb7, %bb6, %bb5, %bb4, %bb8
  %0 = load i32, ptr %alloca1, align 4, !dbg !370
  store i32 %0, ptr %alloca, align 4
  %1 = load i32, ptr %alloca, align 4, !dbg !367
  ret i32 %1, !dbg !367

bb4:                                              ; preds = %bb0
  %Sub = sub i32 %x, 1, !dbg !371
  store i32 %Sub, ptr %alloca1, align 4, !dbg !371
  br label %bb2, !dbg !373

bb5:                                              ; preds = %bb0
  %Mul = mul i32 %x, 2, !dbg !374
  store i32 %Mul, ptr %alloca1, align 4, !dbg !374
  br label %bb2, !dbg !376

bb6:                                              ; preds = %bb0
  %Mul2 = mul i32 %x, 3, !dbg !377
  store i32 %Mul2, ptr %alloca1, align 4, !dbg !377
  br label %bb2, !dbg !379

bb7:                                              ; preds = %bb0
  %Add = add i32 %x, 4, !dbg !380
  store i32 %Add, ptr %alloca1, align 4, !dbg !380
  br label %bb2, !dbg !382

bb3:                                              ; preds = %bb0
  %Add3 = add i32 %x, 1, !dbg !383
  store i32 %Add3, ptr %alloca1, align 4, !dbg !383
  br label %bb2, !dbg !385
}

define noundef i64 @_CN2tv6widenUHt(i16 noundef %x) #12 gc "cangjie" personality ptr @"__cj_personality_v0$" !dbg !386 !ReflectionFunc !174 {
allocas:
  %alloca = alloca i64, align 8
  br label %bb0

bb0:                                              ; preds = %allocas
  %zextortrunc = zext i16 %x to i64, !dbg !387
  store i64 %zextortrunc, ptr %alloca, align 8
  %0 = load i64, ptr %alloca, align 8, !dbg !387
  ret i64 %0, !dbg !387
}

define noundef i8 @_CN2tv7addByteHaa(i8 noundef %x, i8 noundef %y) #12 gc "cangjie" personality ptr @"__cj_personality_v0$" !dbg !388 !ReflectionFunc !176 {
allocas:
  %alloca = alloca i8, align 1
  br label %bb0

bb0:                                              ; preds = %allocas
  %Add = add i8 %x, %y, !dbg !389
  store i8 %Add, ptr %alloca, align 1
  %0 = load i8, ptr %alloca, align 1, !dbg !389
  ret i8 %0, !dbg !389
}

define noundef i1 @_CN2tv7atLeastHmm(i64 noundef %x, i64 noundef %y) #12 gc "cangjie" personality ptr @"__cj_personality_v0$" !dbg !390 !ReflectionFunc !177 {
allocas:
  %alloca = alloca i1, align 1
  br label %bb0

bb0:                                              ; preds = %allocas
  %GE = icmp uge i64 %x, %y, !dbg !391
  store i1 %GE, ptr %alloca, align 1
  %0 = load i1, ptr %alloca, align 1, !dbg !391
  ret i1 %0, !dbg !391
}

define noundef i16 @_CN2tv7narrowSHj(i32 noundef %x) #12 gc "cangjie" personality ptr @"__cj_personality_v0$" !dbg !392 !ReflectionFunc !179 {
allocas:
  %alloca = alloca i16, align 2
  br label %bb0

bb0:                                              ; preds = %allocas
  %zextortrunc = trunc i32 %x to i16, !dbg !393
  store i16 %zextortrunc, ptr %alloca, align 2
  %0 = load i16, ptr %alloca, align 2, !dbg !393
  ret i16 %0, !dbg !393
}

define noundef i32 @_CN2tv7optWordHNNat6OptionIiE(ptr noalias %x) #12 gc "cangjie" personality ptr @"__cj_personality_v0$" !dbg !394 !cj.param.layouts !395 !ReflectionFunc !181 {
allocas:
  %alloca = alloca i32, align 4
  %alloca1 = alloca i32, align 4
  br label %bb0

bb0:                                              ; preds = %allocas
  %0 = getelementptr inbounds nuw %"enum.std.core:Option<Int32>", ptr %x, i32 0, i32 0, !dbg !396
  %1 = load i1, ptr %0, align 1, !dbg !396
  %Equal = icmp eq i1 %1, false, !dbg !397
  br i1 %Equal, label %bb5, label %bb3, !dbg !399

bb5:                                              ; preds = %bb0
  %2 = getelementptr inbounds nuw %"enum.std.core:Option<Int32>", ptr %x, i32 0, i32 1, !dbg !396
  %3 = load i32, ptr %2, align 1, !dbg !396
  %Add = add i32 %3, 1, !dbg !400
  store i32 %Add, ptr %alloca1, align 4, !dbg !400
  br label %bb2, !dbg !402

bb2:                                              ; preds = %bb9, %bb3, %bb5
  %4 = load i32, ptr %alloca1, align 4, !dbg !402
  store i32 %4, ptr %alloca, align 4
  %5 = load i32, ptr %alloca, align 4, !dbg !403
  ret i32 %5, !dbg !403

bb3:                                              ; preds = %bb0
  %6 = getelementptr inbounds nuw %"enum.std.core:Option<Int32>", ptr %x, i32 0, i32 0, !dbg !396
  %7 = load i1, ptr %6, align 1, !dbg !396
  %Equal2 = icmp eq i1 %7, true, !dbg !397
  br i1 %Equal2, label %bb9, label %bb2, !dbg !399

bb9:                                              ; preds = %bb3
  store i32 0, ptr %alloca1, align 4, !dbg !404
  br label %bb2, !dbg !406
}

define noundef i64 @_CN2tv7productHll(i64 noundef %x, i64 noundef %y) #12 gc "cangjie" personality ptr @"__cj_personality_v0$" !dbg !407 !ReflectionFunc !184 {
allocas:
  %alloca = alloca i64, align 8
  br label %bb0

bb0:                                              ; preds = %allocas
  %Mul = mul i64 %x, %y, !dbg !408
  store i64 %Mul, ptr %alloca, align 8
  %0 = load i64, ptr %alloca, align 8, !dbg !408
  ret i64 %0, !dbg !408
}

define noundef i16 @_CN2tv7subWordHtt(i16 noundef %x, i16 noundef %y) #12 gc "cangjie" personality ptr @"__cj_personality_v0$" !dbg !409 !ReflectionFunc !185 {
allocas:
  %alloca = alloca i16, align 2
  br label %bb0

bb0:                                              ; preds = %allocas
  %Sub = sub i16 %x, %y, !dbg !410
  store i16 %Sub, ptr %alloca, align 2
  %0 = load i16, ptr %alloca, align 2, !dbg !410
  ret i16 %0, !dbg !410
}

; Function Attrs: inlinehint
define noundef i32 @_CN2tv8quotientHii(i32 noundef %x, i32 noundef %y) #14 gc "cangjie" personality ptr @"__cj_personality_v0$" !dbg !411 !ReflectionFunc !186 {
allocas:
  %alloca = alloca i32, align 4
  %0 = alloca i32, align 4
  br label %bb0

bb0:                                              ; preds = %allocas
  %div.min = icmp eq i32 %x, -2147483648, !dbg !412
  %div.neg.one = icmp eq i32 %y, -1, !dbg !412
  %1 = and i1 %div.min, %div.neg.one, !dbg !412
  %2 = call i1 @llvm.expect.i1(i1 %1, i1 false), !dbg !412
  br i1 %2, label %overflow, label %normal, !dbg !412

normal:                                           ; preds = %bb0
  %div.zero = icmp eq i32 %y, 0, !dbg !412
  br i1 %div.zero, label %divisorIs0, label %divisorIsNot0, !dbg !412, !prof !234

divisorIs0:                                       ; preds = %normal
  call void @"rt$CreateArithmeticException_msg.cold.$const_cjstring.c-J6RJj+YQj"(), !dbg !412
  unreachable, !dbg !412

divisorIsNot0:                                    ; preds = %normal
  %div = sdiv i32 %x, %y, !dbg !412
  store i32 %div, ptr %0, align 4, !dbg !412
  br label %end, !dbg !412

overflow:                                         ; preds = %bb0
  store i32 -2147483648, ptr %0, align 4, !dbg !412
  br label %end, !dbg !412

end:                                              ; preds = %overflow, %divisorIsNot0
  %3 = load i32, ptr %0, align 4, !dbg !412
  store i32 %3, ptr %alloca, align 4
  %4 = load i32, ptr %alloca, align 4, !dbg !412
  ret i32 %4, !dbg !412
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

define noundef i64 @_CN2tv8toSignedHj(i32 noundef %x) #12 gc "cangjie" personality ptr @"__cj_personality_v0$" !dbg !413 !ReflectionFunc !187 {
allocas:
  %alloca = alloca i64, align 8
  br label %bb0

bb0:                                              ; preds = %allocas
  %zextortrunc = zext i32 %x to i64, !dbg !414
  store i64 %zextortrunc, ptr %alloca, align 8
  %0 = load i64, ptr %alloca, align 8, !dbg !414
  ret i64 %0, !dbg !414
}

define noundef i1 @_CN2tv9differentHii(i32 noundef %x, i32 noundef %y) #12 gc "cangjie" personality ptr @"__cj_personality_v0$" !dbg !415 !ReflectionFunc !188 {
allocas:
  %alloca = alloca i1, align 1
  br label %bb0

bb0:                                              ; preds = %allocas
  %NotEqual = icmp ne i32 %x, %y, !dbg !416
  store i1 %NotEqual, ptr %alloca, align 1
  %0 = load i1, ptr %alloca, align 1, !dbg !416
  ret i1 %0, !dbg !416
}

define noundef i1 @_CN2tv9noneFirstHNNat6OptionICNat6ObjectEE(ptr addrspace(1) %x) #12 gc "cangjie" personality ptr @"__cj_personality_v0$" !dbg !417 !ReflectionFunc !189 {
allocas:
  %alloca = alloca i1, align 1
  %alloca1 = alloca i1, align 1
  br label %bb0

bb0:                                              ; preds = %allocas
  %0 = icmp eq ptr addrspace(1) %x, null, !dbg !418
  %Equal = icmp eq i1 %0, true, !dbg !419
  br i1 %Equal, label %bb4, label %bb3, !dbg !421

bb4:                                              ; preds = %bb0
  store i1 true, ptr %alloca1, align 1, !dbg !422
  br label %bb2, !dbg !424

bb2:                                              ; preds = %bb9, %bb3, %bb4
  %1 = load i1, ptr %alloca1, align 1, !dbg !424
  store i1 %1, ptr %alloca, align 1
  %2 = load i1, ptr %alloca, align 1, !dbg !425
  ret i1 %2, !dbg !425

bb3:                                              ; preds = %bb0
  %3 = icmp eq ptr addrspace(1) %x, null, !dbg !418
  %Equal2 = icmp eq i1 %3, false, !dbg !419
  br i1 %Equal2, label %bb9, label %bb2, !dbg !421

bb9:                                              ; preds = %bb3
  store i1 false, ptr %alloca1, align 1, !dbg !426
  br label %bb2, !dbg !428
}

; Function Attrs: inlinehint
define noundef i64 @_CN2tv9quotientUHmm(i64 noundef %x, i64 noundef %y) #14 gc "cangjie" personality ptr @"__cj_personality_v0$" !dbg !429 !ReflectionFunc !190 {
allocas:
  %alloca = alloca i64, align 8
  br label %bb0

bb0:                                              ; preds = %allocas
  %div.zero = icmp eq i64 %y, 0, !dbg !430
  br i1 %div.zero, label %divisorIs0, label %divisorIsNot0, !dbg !430, !prof !234

divisorIs0:                                       ; preds = %bb0
  call void @"rt$CreateArithmeticException_msg.cold.$const_cjstring.c-J6RJj+YQj"(), !dbg !430
  unreachable, !dbg !430

divisorIsNot0:                                    ; preds = %bb0
  %div = udiv i64 %x, %y, !dbg !430
  store i64 %div, ptr %alloca, align 8
  %0 = load i64, ptr %alloca, align 8, !dbg !430
  ret i64 %0, !dbg !430
}

define noundef i32 @_CN2tv9roundTripHl(i64 noundef %x) #12 gc "cangjie" personality ptr @"__cj_personality_v0$" !dbg !431 !ReflectionFunc !191 {
allocas:
  %alloca = alloca i32, align 4
  br label %bb0

bb0:                                              ; preds = %allocas
  %sextortrunc = trunc i64 %x to i8, !dbg !432
  %sextortrunc1 = sext i8 %sextortrunc to i32, !dbg !433
  store i32 %sextortrunc1, ptr %alloca, align 4
  %0 = load i32, ptr %alloca, align 4, !dbg !433
  ret i32 %0, !dbg !433
}

define noundef i32 @_CN2tv9tokenKindHNNY_5TokenE(ptr noalias %x) #12 gc "cangjie" personality ptr @"__cj_personality_v0$" !dbg !434 !ReflectionFunc !192 {
allocas:
  %alloca = alloca i32, align 4
  %alloca1 = alloca i32, align 4
  br label %bb0

bb0:                                              ; preds = %allocas
  %0 = load i32, ptr %x, align 1, !dbg !435, !range !305
  switch i32 %0, label %bb6 [
    i32 0, label %bb3
    i32 1, label %bb4
    i32 2, label %bb5
  ], !dbg !435

bb6:                                              ; preds = %bb0
  %1 = load i32, ptr %alloca, align 4, !dbg !435
  ret i32 %1, !dbg !435

bb3:                                              ; preds = %bb0
  store i32 9, ptr %alloca1, align 4, !dbg !436
  br label %bb2, !dbg !435

bb2:                                              ; preds = %bb5, %bb4, %bb3
  %2 = load i32, ptr %alloca1, align 4, !dbg !435
  store i32 %2, ptr %alloca, align 4
  %3 = load i32, ptr %alloca, align 4, !dbg !437
  ret i32 %3, !dbg !437

bb4:                                              ; preds = %bb0
  store i32 8, ptr %alloca1, align 4, !dbg !438
  br label %bb2, !dbg !435

bb5:                                              ; preds = %bb0
  store i32 7, ptr %alloca1, align 4, !dbg !439
  br label %bb2, !dbg !435
}

define internal nonnull align 8 dereferenceable(48) ptr addrspace(1) @"_CNat13ArrayIteratorICNat17StackTraceElementEE6<init>HRNat5ArrayIY2_E"(ptr addrspace(1) noalias nonnull align 8 dereferenceable(48) %this, ptr noalias readonly captures(none) dereferenceable(24) %data, ptr %outerTI) #12 gc "cangjie" personality ptr @"__cj_personality_v0$" !dbg !440 !cj.param.layouts !442 {
allocas:
  %alloca = alloca ptr addrspace(1), align 8
  store ptr addrspace(1) null, ptr %alloca, align 8
  br label %bb0

bb0:                                              ; preds = %allocas
  store ptr addrspace(1) null, ptr %alloca, align 8, !dbg !443
  store ptr addrspace(1) %this, ptr %alloca, align 8
  br label %bb01, !dbg !444

bb01:                                             ; preds = %bb0
  br label %bb1, !dbg !444

bb1:                                              ; preds = %bb01
  store ptr addrspace(1) %this, ptr %alloca, align 8
  %0 = getelementptr ptr, ptr addrspace(1) %this, i32 1, !dbg !445
  %store.elem.addr = getelementptr inbounds nuw %"ObjLayout.std.core:ArrayIterator<T>", ptr addrspace(1) %0, i32 0, i32 0, !dbg !445
  call void @llvm.cj.gcwrite.struct.p0.i64(ptr addrspace(1) %this, ptr addrspace(1) %store.elem.addr, ptr %data, i64 24), !dbg !445, !AggType !60
  %field = getelementptr inbounds nuw %"record.std.core:Array<T>", ptr %data, i32 0, i32 2, !dbg !446
  %1 = load i64, ptr %field, align 1, !dbg !446, !range !447
  %2 = getelementptr ptr, ptr addrspace(1) %this, i32 1, !dbg !448
  %store.elem.addr2 = getelementptr inbounds nuw %"ObjLayout.std.core:ArrayIterator<T>", ptr addrspace(1) %2, i32 0, i32 1, !dbg !448
  store i64 %1, ptr addrspace(1) %store.elem.addr2, align 8, !dbg !448
  %3 = getelementptr ptr, ptr addrspace(1) %this, i32 1, !dbg !449
  %store.elem.addr3 = getelementptr inbounds nuw %"ObjLayout.std.core:ArrayIterator<T>", ptr addrspace(1) %3, i32 0, i32 2, !dbg !449
  store i64 0, ptr addrspace(1) %store.elem.addr3, align 8, !dbg !449
  %4 = load ptr addrspace(1), ptr %alloca, align 8, !dbg !443
  ret ptr addrspace(1) %4, !dbg !443
}

; Function Attrs: nounwind willreturn memory(argmem: readwrite)
declare void @llvm.cj.gcwrite.struct.p0.i64(ptr addrspace(1), ptr addrspace(1) noalias writeonly captures(none), ptr noalias readonly captures(none), i64) #20

; Function Attrs: inlinehint
define internal void @"_CNat13ArrayIteratorIG_E4nextHv$devirt$2056$Ptv"(ptr noalias writable sret(%"enum.std.core:Option<Int64>") %0, ptr addrspace(1) align 8 dereferenceable_or_null(48) %this) #14 gc "cangjie" personality ptr @"__cj_personality_v0$" !dbg !450 {
allocas:
  %1 = alloca %"record.std.core:Array<T>", align 8
  call void @llvm.cj.memset.p0(ptr align 8 %1, i8 0, i64 24, i1 false)
  %call.sret = alloca %"record.std.core:String", align 8
  call void @llvm.cj.memset.p0(ptr align 8 %call.sret, i8 0, i64 16, i1 false)
  %enum.val = alloca %"enum.std.core:Option<Int64>", align 8
  %enum.val10 = alloca %"enum.std.core:Option<Int64>", align 8
  br label %bb0

bb0:                                              ; preds = %allocas
  %2 = getelementptr ptr, ptr addrspace(1) %this, i32 1, !dbg !451
  %gep = getelementptr inbounds nuw %"ObjLayout.std.core:ArrayIterator<T>", ptr addrspace(1) %2, i32 0, i32 2, !dbg !451
  %3 = load i64, ptr addrspace(1) %gep, align 8, !dbg !451
  %4 = getelementptr ptr, ptr addrspace(1) %this, i32 1, !dbg !452
  %gep2 = getelementptr inbounds nuw %"ObjLayout.std.core:ArrayIterator<T>", ptr addrspace(1) %4, i32 0, i32 1, !dbg !452
  %5 = load i64, ptr addrspace(1) %gep2, align 8, !dbg !452, !cj.final !7
  %LT = icmp slt i64 %3, %5, !dbg !451
  br i1 %LT, label %bb3, label %bb5, !dbg !453

bb3:                                              ; preds = %bb0
  %6 = getelementptr ptr, ptr addrspace(1) %this, i32 1, !dbg !454
  %gep3 = getelementptr inbounds nuw %"ObjLayout.std.core:ArrayIterator<T>", ptr addrspace(1) %6, i32 0, i32 0, !dbg !454
  %7 = getelementptr inbounds nuw %"record.std.core:Array<T>", ptr addrspace(1) %gep3, i32 0, i32 0, !dbg !454
  %gcread.ref = load ptr addrspace(1), ptr addrspace(1) %7, align 8, !dbg !454
  %8 = getelementptr inbounds nuw %"record.std.core:Array<T>", ptr %1, i32 0, i32 0, !dbg !454
  store ptr addrspace(1) %gcread.ref, ptr %8, align 8, !dbg !454
  %9 = getelementptr inbounds nuw %"record.std.core:Array<T>", ptr addrspace(1) %gep3, i32 0, i32 1, !dbg !454
  %10 = load i64, ptr addrspace(1) %9, align 8, !dbg !454
  %11 = getelementptr inbounds nuw %"record.std.core:Array<T>", ptr %1, i32 0, i32 1, !dbg !454
  store i64 %10, ptr %11, align 8, !dbg !454
  %12 = getelementptr inbounds nuw %"record.std.core:Array<T>", ptr addrspace(1) %gep3, i32 0, i32 2, !dbg !454
  %13 = load i64, ptr addrspace(1) %12, align 8, !dbg !454, !range !447
  %14 = getelementptr inbounds nuw %"record.std.core:Array<T>", ptr %1, i32 0, i32 2, !dbg !454
  store i64 %13, ptr %14, align 8, !dbg !454
  %15 = getelementptr ptr, ptr addrspace(1) %this, i32 1, !dbg !455
  %gep4 = getelementptr inbounds nuw %"ObjLayout.std.core:ArrayIterator<T>", ptr addrspace(1) %15, i32 0, i32 2, !dbg !455
  %16 = load i64, ptr addrspace(1) %gep4, align 8, !dbg !455
  %field = getelementptr inbounds nuw %"record.std.core:Array<T>", ptr %1, i32 0, i32 2, !dbg !454
  %17 = load i64, ptr %field, align 8, !dbg !454, !range !447
  %GE = icmp uge i64 %16, %17, !dbg !454
  br i1 %GE, label %bb31, label %bb2, !dbg !454, !prof !234

bb31:                                             ; preds = %bb3
  %field5 = getelementptr inbounds nuw %"record.std.core:Array<T>", ptr %1, i32 0, i32 2, !dbg !454
  %18 = load i64, ptr %field5, align 8, !dbg !454, !range !447
  call void @"_CNatUarray$37arrayIndexOutOfBoundsExceptionMessageHll"(ptr noalias writable sret(%"record.std.core:String") %call.sret, i64 %18, i64 %16), !dbg !454
  %class.alloc = call noalias ptr addrspace(1) @llvm.cj.malloc.object(ptr @"std.core:IndexOutOfBoundsException.ti", i32 56), !dbg !454
  %call = call ptr addrspace(1) @"_CNat25IndexOutOfBoundsException6<init>HRNat6StringE"(ptr addrspace(1) %class.alloc, ptr %call.sret, ptr @"std.core:IndexOutOfBoundsException.ti"), !dbg !454
  call void @llvm.cj.throw.exception(ptr addrspace(1) %call) #35, !dbg !454
  unreachable, !dbg !454

bb2:                                              ; preds = %bb3
  %field6 = getelementptr inbounds nuw %"record.std.core:Array<T>", ptr %1, i32 0, i32 0, !dbg !454
  %19 = load ptr addrspace(1), ptr %field6, align 8, !dbg !454
  %field7 = getelementptr inbounds nuw %"record.std.core:Array<T>", ptr %1, i32 0, i32 1, !dbg !454
  %20 = load i64, ptr %field7, align 8, !dbg !454, !range !447
  %Add = add i64 %20, %16, !dbg !454
  %21 = getelementptr inbounds ptr, ptr addrspace(1) %19, i32 1, !dbg !454
  %arr.idx.get.gep = getelementptr inbounds %ArrayLayout.Int64, ptr addrspace(1) %21, i32 0, i32 1, i64 %Add, !dbg !454
  %arr.idx.get = load i64, ptr addrspace(1) %arr.idx.get.gep, align 1, !dbg !454
  %22 = getelementptr inbounds nuw %"enum.std.core:Option<Int64>", ptr %enum.val, i32 0, i32 0, !dbg !456
  store i1 false, ptr %22, align 8, !dbg !456
  %23 = getelementptr inbounds nuw %"enum.std.core:Option<Int64>", ptr %enum.val, i32 0, i32 1, !dbg !456
  store i64 %arr.idx.get, ptr %23, align 8, !dbg !456
  %24 = getelementptr ptr, ptr addrspace(1) %this, i32 1, !dbg !457
  %gep8 = getelementptr inbounds nuw %"ObjLayout.std.core:ArrayIterator<T>", ptr addrspace(1) %24, i32 0, i32 2, !dbg !457
  %25 = load i64, ptr addrspace(1) %gep8, align 8, !dbg !457
  %Add9 = add i64 %25, 1, !dbg !458
  %26 = getelementptr ptr, ptr addrspace(1) %this, i32 1, !dbg !457
  %store.elem.addr = getelementptr inbounds nuw %"ObjLayout.std.core:ArrayIterator<T>", ptr addrspace(1) %26, i32 0, i32 2, !dbg !457
  store i64 %Add9, ptr addrspace(1) %store.elem.addr, align 8, !dbg !457
  call void @llvm.cj.copy.no.ref.struct.i64(ptr %0, ptr %enum.val, i64 16), !AggType !78
  ret void, !dbg !457

bb5:                                              ; preds = %bb0
  %27 = getelementptr inbounds nuw %"enum.std.core:Option<Int64>", ptr %enum.val10, i32 0, i32 0, !dbg !459
  store i1 true, ptr %27, align 8, !dbg !459
  %28 = getelementptr inbounds nuw %"enum.std.core:Option<Int64>", ptr %enum.val10, i32 0, i32 1, !dbg !459
  store i64 0, ptr %28, align 8, !dbg !459
  call void @llvm.cj.copy.no.ref.struct.i64(ptr %0, ptr %enum.val10, i64 16), !AggType !78
  ret void, !dbg !457
}

define available_externally void @"_CNatUarray$37arrayIndexOutOfBoundsExceptionMessageHll"(ptr noalias writable sret(%"record.std.core:String") %0, i64 noundef %arraySize, i64 noundef %index) #12 gc "cangjie" !dbg !460 !LinkageType !462 {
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
  %class.alloc = call noalias ptr addrspace(1) @llvm.cj.malloc.object(ptr @"std.core:StringBuilder.ti", i32 32), !dbg !463
  %call = call ptr addrspace(1) @"_CNat13StringBuilder6<init>Hl"(ptr addrspace(1) %class.alloc, i64 75, ptr @"std.core:StringBuilder.ti"), !dbg !463
  %1 = call ptr addrspace(1) @llvm.cj.gcread.static.ref(ptr @.cjstring.backing), !dbg !464
  %2 = getelementptr inbounds nuw %"record.std.core:String", ptr %string.literal, i32 0, i32 0, !dbg !464
  store ptr addrspace(1) %1, ptr %2, align 8, !dbg !464
  %3 = load i32, ptr getelementptr inbounds nuw (%"record.std.core:String", ptr @"$const_cjstring.2ZHBCuo3aLV", i32 0, i32 1), align 1, !dbg !464
  %4 = getelementptr inbounds nuw %"record.std.core:String", ptr %string.literal, i32 0, i32 1, !dbg !464
  store i32 %3, ptr %4, align 8, !dbg !464
  %5 = getelementptr inbounds nuw %"record.std.core:String", ptr %string.literal, i32 0, i32 2, !dbg !464
  store i32 31, ptr %5, align 4, !dbg !464
  call void @_CNat13StringBuilder6appendHRNat6StringE(ptr noalias writable sret(%Unit.Type) %call.sret, ptr addrspace(1) %call, ptr %string.literal, ptr @"std.core:StringBuilder.ti"), !dbg !464
  call void @_CNat13StringBuilder6appendHl(ptr noalias writable sret(%Unit.Type) %call.sret, ptr addrspace(1) %call, i64 %index, ptr @"std.core:StringBuilder.ti"), !dbg !465
  %6 = call ptr addrspace(1) @llvm.cj.gcread.static.ref(ptr @.cjstring.backing), !dbg !466
  %7 = getelementptr inbounds nuw %"record.std.core:String", ptr %string.literal2, i32 0, i32 0, !dbg !466
  store ptr addrspace(1) %6, ptr %7, align 8, !dbg !466
  %8 = load i32, ptr getelementptr inbounds nuw (%"record.std.core:String", ptr @"$const_cjstring.2SRLaC8vdDF", i32 0, i32 1), align 1, !dbg !466
  %9 = getelementptr inbounds nuw %"record.std.core:String", ptr %string.literal2, i32 0, i32 1, !dbg !466
  store i32 %8, ptr %9, align 8, !dbg !466
  %10 = getelementptr inbounds nuw %"record.std.core:String", ptr %string.literal2, i32 0, i32 2, !dbg !466
  store i32 22, ptr %10, align 4, !dbg !466
  call void @_CNat13StringBuilder6appendHRNat6StringE(ptr noalias writable sret(%Unit.Type) %call.sret, ptr addrspace(1) %call, ptr %string.literal2, ptr @"std.core:StringBuilder.ti"), !dbg !466
  call void @_CNat13StringBuilder6appendHl(ptr noalias writable sret(%Unit.Type) %call.sret, ptr addrspace(1) %call, i64 %arraySize, ptr @"std.core:StringBuilder.ti"), !dbg !467
  %11 = call ptr addrspace(1) @llvm.cj.gcread.static.ref(ptr @.cjstring.backing), !dbg !468
  %12 = getelementptr inbounds nuw %"record.std.core:String", ptr %string.literal5, i32 0, i32 0, !dbg !468
  store ptr addrspace(1) %11, ptr %12, align 8, !dbg !468
  %13 = load i32, ptr getelementptr inbounds nuw (%"record.std.core:String", ptr @"$const_cjstring.eQR+XJ4ePVG", i32 0, i32 1), align 1, !dbg !468
  %14 = getelementptr inbounds nuw %"record.std.core:String", ptr %string.literal5, i32 0, i32 1, !dbg !468
  store i32 %13, ptr %14, align 8, !dbg !468
  %15 = getelementptr inbounds nuw %"record.std.core:String", ptr %string.literal5, i32 0, i32 2, !dbg !468
  store i32 2, ptr %15, align 4, !dbg !468
  call void @_CNat13StringBuilder6appendHRNat6StringE(ptr noalias writable sret(%Unit.Type) %call.sret, ptr addrspace(1) %call, ptr %string.literal5, ptr @"std.core:StringBuilder.ti"), !dbg !468
  call void @_CNat13StringBuilder8toStringHv(ptr noalias writable sret(%"record.std.core:String") %0, ptr addrspace(1) %call, ptr @"std.core:StringBuilder.ti"), !dbg !463
  ret void, !dbg !469
}

declare ptr addrspace(1) @llvm.cj.malloc.object(ptr, i32)

define available_externally nonnull align 8 dereferenceable(64) ptr addrspace(1) @"_CNat25IndexOutOfBoundsException6<init>HRNat6StringE"(ptr addrspace(1) noalias nonnull align 8 dereferenceable(64) %this, ptr noalias readonly captures(none) %message, ptr %outerTI) #12 gc "cangjie" !dbg !470 !cj.param.layouts !472 !LinkageType !462 {
allocas:
  %alloca = alloca ptr addrspace(1), align 8
  store ptr addrspace(1) null, ptr %alloca, align 8
  br label %bb0

bb0:                                              ; preds = %allocas
  store ptr addrspace(1) null, ptr %alloca, align 8, !dbg !473
  store ptr addrspace(1) %this, ptr %alloca, align 8
  %call = call ptr addrspace(1) @"_CNat9Exception6<init>HRNat6StringE"(ptr addrspace(1) %this, ptr %message, ptr @"std.core:Exception.ti"), !dbg !474
  store ptr addrspace(1) %call, ptr %alloca, align 8
  %0 = load ptr addrspace(1), ptr %alloca, align 8, !dbg !473
  ret ptr addrspace(1) %0, !dbg !473
}

; Function Attrs: nounwind memory(argmem: readwrite)
declare void @llvm.cj.copy.no.ref.struct.i64(ptr writeonly captures(none), ptr readonly captures(none), i64) #21

define internal nonnull align 8 dereferenceable(48) ptr addrspace(1) @"_CNat13ArrayIteratorIhE6<init>HRNat5ArrayIhE"(ptr addrspace(1) noalias nonnull align 8 dereferenceable(48) %this, ptr noalias readonly captures(none) dereferenceable(24) %data, ptr %outerTI) #12 gc "cangjie" personality ptr @"__cj_personality_v0$" !dbg !475 !cj.param.layouts !442 {
allocas:
  %alloca = alloca ptr addrspace(1), align 8
  store ptr addrspace(1) null, ptr %alloca, align 8
  br label %bb0

bb0:                                              ; preds = %allocas
  store ptr addrspace(1) null, ptr %alloca, align 8, !dbg !476
  store ptr addrspace(1) %this, ptr %alloca, align 8
  br label %bb01, !dbg !477

bb01:                                             ; preds = %bb0
  br label %bb1, !dbg !477

bb1:                                              ; preds = %bb01
  store ptr addrspace(1) %this, ptr %alloca, align 8
  %0 = getelementptr ptr, ptr addrspace(1) %this, i32 1, !dbg !478
  %store.elem.addr = getelementptr inbounds nuw %"ObjLayout.std.core:ArrayIterator<T>", ptr addrspace(1) %0, i32 0, i32 0, !dbg !478
  call void @llvm.cj.gcwrite.struct.p0.i64(ptr addrspace(1) %this, ptr addrspace(1) %store.elem.addr, ptr %data, i64 24), !dbg !478, !AggType !60
  %field = getelementptr inbounds nuw %"record.std.core:Array<T>", ptr %data, i32 0, i32 2, !dbg !479
  %1 = load i64, ptr %field, align 1, !dbg !479, !range !447
  %2 = getelementptr ptr, ptr addrspace(1) %this, i32 1, !dbg !480
  %store.elem.addr2 = getelementptr inbounds nuw %"ObjLayout.std.core:ArrayIterator<T>", ptr addrspace(1) %2, i32 0, i32 1, !dbg !480
  store i64 %1, ptr addrspace(1) %store.elem.addr2, align 8, !dbg !480
  %3 = getelementptr ptr, ptr addrspace(1) %this, i32 1, !dbg !481
  %store.elem.addr3 = getelementptr inbounds nuw %"ObjLayout.std.core:ArrayIterator<T>", ptr addrspace(1) %3, i32 0, i32 2, !dbg !481
  store i64 0, ptr addrspace(1) %store.elem.addr3, align 8, !dbg !481
  %4 = load ptr addrspace(1), ptr %alloca, align 8, !dbg !476
  ret ptr addrspace(1) %4, !dbg !476
}

define internal nonnull align 8 dereferenceable(48) ptr addrspace(1) @"_CNat13ArrayIteratorIlE6<init>HRNat5ArrayIlE"(ptr addrspace(1) noalias nonnull align 8 dereferenceable(48) %this, ptr noalias readonly captures(none) dereferenceable(24) %data, ptr %outerTI) #12 gc "cangjie" personality ptr @"__cj_personality_v0$" !dbg !482 !cj.param.layouts !442 {
allocas:
  %alloca = alloca ptr addrspace(1), align 8
  store ptr addrspace(1) null, ptr %alloca, align 8
  br label %bb0

bb0:                                              ; preds = %allocas
  store ptr addrspace(1) null, ptr %alloca, align 8, !dbg !483
  store ptr addrspace(1) %this, ptr %alloca, align 8
  br label %bb01, !dbg !484

bb01:                                             ; preds = %bb0
  br label %bb1, !dbg !484

bb1:                                              ; preds = %bb01
  store ptr addrspace(1) %this, ptr %alloca, align 8
  %0 = getelementptr ptr, ptr addrspace(1) %this, i32 1, !dbg !485
  %store.elem.addr = getelementptr inbounds nuw %"ObjLayout.std.core:ArrayIterator<T>", ptr addrspace(1) %0, i32 0, i32 0, !dbg !485
  call void @llvm.cj.gcwrite.struct.p0.i64(ptr addrspace(1) %this, ptr addrspace(1) %store.elem.addr, ptr %data, i64 24), !dbg !485, !AggType !60
  %field = getelementptr inbounds nuw %"record.std.core:Array<T>", ptr %data, i32 0, i32 2, !dbg !486
  %1 = load i64, ptr %field, align 1, !dbg !486, !range !447
  %2 = getelementptr ptr, ptr addrspace(1) %this, i32 1, !dbg !487
  %store.elem.addr2 = getelementptr inbounds nuw %"ObjLayout.std.core:ArrayIterator<T>", ptr addrspace(1) %2, i32 0, i32 1, !dbg !487
  store i64 %1, ptr addrspace(1) %store.elem.addr2, align 8, !dbg !487
  %3 = getelementptr ptr, ptr addrspace(1) %this, i32 1, !dbg !488
  %store.elem.addr3 = getelementptr inbounds nuw %"ObjLayout.std.core:ArrayIterator<T>", ptr addrspace(1) %3, i32 0, i32 2, !dbg !488
  store i64 0, ptr addrspace(1) %store.elem.addr3, align 8, !dbg !488
  %4 = load ptr addrspace(1), ptr %alloca, align 8, !dbg !483
  ret ptr addrspace(1) %4, !dbg !483
}

define internal nonnull align 8 dereferenceable(40) ptr addrspace(1) @"_CNat13RangeIteratorIlE6<init>Hlllb"(ptr addrspace(1) noalias nonnull align 8 dereferenceable(40) %this, i64 noundef %first, i64 noundef %last, i64 noundef %step, i1 noundef %isEmpty, ptr %outerTI) #12 gc "cangjie" personality ptr @"__cj_personality_v0$" !dbg !489 {
allocas:
  %alloca = alloca ptr addrspace(1), align 8
  store ptr addrspace(1) null, ptr %alloca, align 8
  br label %bb0

bb0:                                              ; preds = %allocas
  store ptr addrspace(1) null, ptr %alloca, align 8, !dbg !491
  store ptr addrspace(1) %this, ptr %alloca, align 8
  br label %bb01, !dbg !492

bb01:                                             ; preds = %bb0
  br label %bb1, !dbg !492

bb1:                                              ; preds = %bb01
  store ptr addrspace(1) %this, ptr %alloca, align 8
  %0 = getelementptr ptr, ptr addrspace(1) %this, i32 1, !dbg !493
  %store.elem.addr = getelementptr inbounds nuw %"ObjLayout.std.core:RangeIterator<Int64>", ptr addrspace(1) %0, i32 0, i32 0, !dbg !493
  store i64 %last, ptr addrspace(1) %store.elem.addr, align 8, !dbg !493
  %1 = getelementptr ptr, ptr addrspace(1) %this, i32 1, !dbg !494
  %store.elem.addr2 = getelementptr inbounds nuw %"ObjLayout.std.core:RangeIterator<Int64>", ptr addrspace(1) %1, i32 0, i32 1, !dbg !494
  store i64 %step, ptr addrspace(1) %store.elem.addr2, align 8, !dbg !494
  %2 = getelementptr ptr, ptr addrspace(1) %this, i32 1, !dbg !495
  %store.elem.addr3 = getelementptr inbounds nuw %"ObjLayout.std.core:RangeIterator<Int64>", ptr addrspace(1) %2, i32 0, i32 2, !dbg !495
  store i64 %first, ptr addrspace(1) %store.elem.addr3, align 8, !dbg !495
  %Not = xor i1 %isEmpty, true, !dbg !496
  %3 = getelementptr ptr, ptr addrspace(1) %this, i32 1, !dbg !497
  %store.elem.addr4 = getelementptr inbounds nuw %"ObjLayout.std.core:RangeIterator<Int64>", ptr addrspace(1) %3, i32 0, i32 3, !dbg !497
  store i1 %Not, ptr addrspace(1) %store.elem.addr4, align 8, !dbg !497
  %4 = load ptr addrspace(1), ptr %alloca, align 8, !dbg !491
  ret ptr addrspace(1) %4, !dbg !491
}

define internal noundef i64 @_CNat3minIlHllRNat5ArrayIlE(i64 noundef %a, i64 noundef %b, ptr noalias readonly captures(none) dereferenceable(24) %others) #12 gc "cangjie" personality ptr @"__cj_personality_v0$" !dbg !498 !cj.param.layouts !500 {
allocas:
  %alloca = alloca i64, align 8
  %min = alloca i64, align 8
  %alloca3 = alloca i64, align 8
  %call.sret = alloca %"enum.std.core:Option<Int64>", align 8
  br label %bb0

bb0:                                              ; preds = %allocas
  %LT = icmp slt i64 %a, %b, !dbg !501
  br i1 %LT, label %bb3, label %bb4, !dbg !502

bb3:                                              ; preds = %bb0
  store i64 %a, ptr %alloca3, align 8, !dbg !502
  br label %bb2, !dbg !503

bb2:                                              ; preds = %bb4, %bb3
  %0 = load i64, ptr %alloca3, align 8, !dbg !502
  store i64 %0, ptr %min, align 8, !dbg !504
  %field = getelementptr inbounds nuw %"record.std.core:Array<T>", ptr %others, i32 0, i32 2, !dbg !505
  %1 = load i64, ptr %field, align 1, !dbg !505, !range !447
  %Equal = icmp eq i64 %1, 0, !dbg !505
  br i1 %Equal, label %bb6, label %bb01, !dbg !506

bb6:                                              ; preds = %bb2
  store i64 %0, ptr %alloca, align 8
  %2 = load i64, ptr %alloca, align 8, !dbg !503
  ret i64 %2, !dbg !503

bb01:                                             ; preds = %bb2
  %class.alloc = call noalias ptr addrspace(1) @llvm.cj.malloc.object(ptr @"std.core:ArrayIterator<Int64>.ti", i32 40), !dbg !507
  %call = call ptr addrspace(1) @"_CNat13ArrayIteratorIlE6<init>HRNat5ArrayIlE"(ptr addrspace(1) %class.alloc, ptr %others, ptr @"std.core:ArrayIterator<Int64>.ti"), !dbg !507
  br label %bb9, !dbg !503

bb9:                                              ; preds = %bb29, %bb20, %bb13, %bb01
  call void @"_CNat13ArrayIteratorIG_E4nextHv$devirt$2056$Ptv"(ptr noalias writable sret(%"enum.std.core:Option<Int64>") %call.sret, ptr addrspace(1) %call), !dbg !508
  %3 = getelementptr inbounds nuw %"enum.std.core:Option<Int64>", ptr %call.sret, i32 0, i32 0, !dbg !511
  %4 = load i1, ptr %3, align 8, !dbg !511
  %Equal4 = icmp eq i1 %4, true, !dbg !512
  br i1 %Equal4, label %bb10, label %bb13, !dbg !514

bb10:                                             ; preds = %bb9
  %5 = load i64, ptr %min, align 8, !dbg !515
  store i64 %5, ptr %alloca, align 8
  %6 = load i64, ptr %alloca, align 8, !dbg !503
  ret i64 %6, !dbg !503

bb13:                                             ; preds = %bb9
  %7 = getelementptr inbounds nuw %"enum.std.core:Option<Int64>", ptr %call.sret, i32 0, i32 0, !dbg !503
  %8 = load i1, ptr %7, align 8, !dbg !503
  %Equal5 = icmp eq i1 %8, false, !dbg !512
  br i1 %Equal5, label %bb20, label %bb9, !dbg !514

bb20:                                             ; preds = %bb13
  %9 = getelementptr inbounds nuw %"enum.std.core:Option<Int64>", ptr %call.sret, i32 0, i32 1, !dbg !511
  %10 = load i64, ptr %9, align 8, !dbg !511
  %11 = load i64, ptr %min, align 8, !dbg !516
  %GT = icmp sgt i64 %11, %10, !dbg !516
  br i1 %GT, label %bb29, label %bb9, !dbg !519

bb29:                                             ; preds = %bb20
  store i64 %10, ptr %min, align 8, !dbg !520
  br label %bb9, !dbg !521

bb4:                                              ; preds = %bb0
  store i64 %b, ptr %alloca3, align 8, !dbg !502
  br label %bb2, !dbg !503
}

define internal void @"_CNat5ArrayICNat17StackTraceElementEE6<init>Hv"(ptr addrspace(1) noalias %this, ptr addrspace(1) %"$BP", ptr %outerTI) #13 gc "cangjie" personality ptr @"__cj_personality_v0$" !dbg !522 {
bb0:
  br label %bb1, !dbg !523

bb1:                                              ; preds = %bb0
  %store.elem.addr = getelementptr inbounds nuw %"record.std.core:Array<T>", ptr addrspace(1) %this, i32 0, i32 1, !dbg !524
  store i64 0, ptr addrspace(1) %store.elem.addr, align 1, !dbg !524
  %rawarray = call noalias ptr addrspace(1) @llvm.cj.malloc.array(ptr @"RawArray<std.core:StackTraceElement>.ti", i64 0, i64 8), !dbg !525
  %store.elem.addr1 = getelementptr inbounds nuw %"record.std.core:Array<T>", ptr addrspace(1) %this, i32 0, i32 0, !dbg !526
  call void (ptr addrspace(1), ptr addrspace(1), ptr addrspace(1), ...) @llvm.cj.gcwrite.ref(ptr addrspace(1) %rawarray, ptr addrspace(1) %"$BP", ptr addrspace(1) %store.elem.addr1, i32 1), !dbg !526
  %store.elem.addr2 = getelementptr inbounds nuw %"record.std.core:Array<T>", ptr addrspace(1) %this, i32 0, i32 2, !dbg !527
  store i64 0, ptr addrspace(1) %store.elem.addr2, align 1, !dbg !527
  ret void, !dbg !523
}

declare ptr addrspace(1) @llvm.cj.malloc.array(ptr, i64, i64)

; Function Attrs: nounwind willreturn memory(argmem: readwrite)
declare void @llvm.cj.gcwrite.ref(ptr addrspace(1), ptr addrspace(1) captures(none), ptr addrspace(1) captures(none), ...) #20

define internal void @_CNat5ArrayIhE10rangeSliceHRNat5RangeIlEl(ptr noalias writable sret(%"record.std.core:Array<T>") %0, ptr noalias readonly captures(none) dereferenceable(24) %this, ptr noalias readonly captures(none) %range, i64 noundef %_, ptr %outerTI) #12 gc "cangjie" personality ptr @"__cj_personality_v0$" !dbg !528 !cj.param.layouts !529 {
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
  %field = getelementptr inbounds nuw %"record.std.core:Range<Int64>", ptr %range, i32 0, i32 2, !dbg !530
  %2 = load i64, ptr %field, align 1, !dbg !530
  %NotEqual = icmp ne i64 %2, 1, !dbg !530
  br i1 %NotEqual, label %cold.raise, label %bb2, !dbg !531, !prof !234

cold.raise:                                       ; preds = %bb0
  call void @_CNat5ArrayIhE10rangeSliceHRNat5RangeIlEl.cold.raise.0(ptr %range), !dbg !532
  unreachable

bb2:                                              ; preds = %bb0
  call void @_CNat5ArrayIhE9normalizeHRNat5RangeIlE(ptr noalias writable sret(%"Tuple<Int64,Int64>") %call.sret2, ptr %this, ptr %range, ptr @"std.core:Array<UInt8>.ti"), !dbg !533
  %field3 = getelementptr inbounds nuw %"Tuple<Int64,Int64>", ptr %call.sret2, i32 0, i32 0, !dbg !534
  %start_ = load i64, ptr %field3, align 8, !dbg !534
  %field4 = getelementptr inbounds nuw %"Tuple<Int64,Int64>", ptr %call.sret2, i32 0, i32 1, !dbg !534
  %end_ = load i64, ptr %field4, align 8, !dbg !534
  %call5 = call i1 @_CNat5ArrayIhE7isLegalHll(ptr %this, i64 %start_, i64 %end_, ptr @"std.core:Array<UInt8>.ti"), !dbg !535
  %Not = xor i1 %call5, true, !dbg !536
  br i1 %Not, label %cold.raise37, label %bb5, !dbg !537, !prof !234

cold.raise37:                                     ; preds = %bb2
  call void @_CNat5ArrayIhE10rangeSliceHRNat5RangeIlEl.cold.raise.1(ptr %this, ptr %range), !dbg !538
  unreachable

bb5:                                              ; preds = %bb2
  %field16 = getelementptr inbounds nuw %"record.std.core:Array<T>", ptr %this, i32 0, i32 0, !dbg !539
  %3 = load ptr addrspace(1), ptr %field16, align 1, !dbg !539
  %field17 = getelementptr inbounds nuw %"record.std.core:Array<T>", ptr %this, i32 0, i32 1, !dbg !540
  %4 = load i64, ptr %field17, align 1, !dbg !540, !range !447
  %add.overflow = call { i64, i1 } @llvm.sadd.with.overflow.i64(i64 %4, i64 %start_), !dbg !540
  %5 = extractvalue { i64, i1 } %add.overflow, 1, !dbg !540
  %6 = call i1 @llvm.expect.i1(i1 %5, i1 false), !dbg !540
  br i1 %6, label %overflow, label %normal, !dbg !540, !prof !234

normal:                                           ; preds = %bb5
  %7 = extractvalue { i64, i1 } %add.overflow, 0, !dbg !540
  %sub.overflow = call { i64, i1 } @llvm.ssub.with.overflow.i64(i64 %end_, i64 %start_), !dbg !541
  %8 = extractvalue { i64, i1 } %sub.overflow, 1, !dbg !541
  %9 = call i1 @llvm.expect.i1(i1 %8, i1 false), !dbg !541
  br i1 %9, label %overflow19, label %normal18, !dbg !541, !prof !234

normal18:                                         ; preds = %normal
  %10 = extractvalue { i64, i1 } %sub.overflow, 0, !dbg !541
  store %"record.std.core:Array<T>" zeroinitializer, ptr %alloca, align 8, !dbg !542
  %store.elem.addr = getelementptr inbounds nuw %"record.std.core:Array<T>", ptr %alloca, i32 0, i32 0, !dbg !542
  store ptr addrspace(1) %3, ptr %store.elem.addr, align 8, !dbg !542
  %store.elem.addr20 = getelementptr inbounds nuw %"record.std.core:Array<T>", ptr %alloca, i32 0, i32 1, !dbg !542
  store i64 %7, ptr %store.elem.addr20, align 8, !dbg !542
  %store.elem.addr21 = getelementptr inbounds nuw %"record.std.core:Array<T>", ptr %alloca, i32 0, i32 2, !dbg !542
  store i64 %10, ptr %store.elem.addr21, align 8, !dbg !542
  %typed.copy.src.field = getelementptr inbounds nuw %"record.std.core:Array<T>", ptr %alloca, i32 0, i32 0, !dbg !542
  %typed.copy.dst.field = getelementptr inbounds nuw %"record.std.core:Array<T>", ptr %1, i32 0, i32 0, !dbg !542
  %typed.copy.leaf = load ptr addrspace(1), ptr %typed.copy.src.field, align 8, !dbg !542
  store ptr addrspace(1) %typed.copy.leaf, ptr %typed.copy.dst.field, align 8, !dbg !542
  %typed.copy.src.field22 = getelementptr inbounds nuw %"record.std.core:Array<T>", ptr %alloca, i32 0, i32 1, !dbg !542
  %typed.copy.dst.field23 = getelementptr inbounds nuw %"record.std.core:Array<T>", ptr %1, i32 0, i32 1, !dbg !542
  %typed.copy.leaf24 = load i64, ptr %typed.copy.src.field22, align 8, !dbg !542
  store i64 %typed.copy.leaf24, ptr %typed.copy.dst.field23, align 8, !dbg !542
  %typed.copy.src.field25 = getelementptr inbounds nuw %"record.std.core:Array<T>", ptr %alloca, i32 0, i32 2, !dbg !542
  %typed.copy.dst.field26 = getelementptr inbounds nuw %"record.std.core:Array<T>", ptr %1, i32 0, i32 2, !dbg !542
  %typed.copy.leaf27 = load i64, ptr %typed.copy.src.field25, align 8, !dbg !542
  store i64 %typed.copy.leaf27, ptr %typed.copy.dst.field26, align 8, !dbg !542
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
  ret void, !dbg !534

overflow19:                                       ; preds = %normal
  call void @"rt$CreateOverflowException_msg.cold.$const_cjstring.7wrqXNUnPzv"(), !dbg !541
  unreachable, !dbg !541

overflow:                                         ; preds = %bb5
  call void @"rt$CreateOverflowException_msg.cold.$const_cjstring.ciQh56PO1Hn"(), !dbg !540
  unreachable, !dbg !540
}

define available_externally void @"_CNatUarray$37arrayInvalidRangeStepExceptionMessageHl"(ptr noalias writable sret(%"record.std.core:String") %0, i64 noundef %rangeStep) #12 gc "cangjie" !dbg !543 !LinkageType !462 {
allocas:
  %call.sret = alloca %Unit.Type, align 8
  %string.literal = alloca %"record.std.core:String", align 8
  call void @llvm.cj.memset.p0(ptr align 8 %string.literal, i8 0, i64 16, i1 false)
  %string.literal2 = alloca %"record.std.core:String", align 8
  call void @llvm.cj.memset.p0(ptr align 8 %string.literal2, i8 0, i64 16, i1 false)
  br label %bb0

bb0:                                              ; preds = %allocas
  %class.alloc = call noalias ptr addrspace(1) @llvm.cj.malloc.object(ptr @"std.core:StringBuilder.ti", i32 32), !dbg !544
  %call = call ptr addrspace(1) @"_CNat13StringBuilder6<init>Hl"(ptr addrspace(1) %class.alloc, i64 45, ptr @"std.core:StringBuilder.ti"), !dbg !544
  %1 = call ptr addrspace(1) @llvm.cj.gcread.static.ref(ptr @.cjstring.backing), !dbg !545
  %2 = getelementptr inbounds nuw %"record.std.core:String", ptr %string.literal, i32 0, i32 0, !dbg !545
  store ptr addrspace(1) %1, ptr %2, align 8, !dbg !545
  %3 = load i32, ptr getelementptr inbounds nuw (%"record.std.core:String", ptr @"$const_cjstring.75WcuTD0aAC", i32 0, i32 1), align 1, !dbg !545
  %4 = getelementptr inbounds nuw %"record.std.core:String", ptr %string.literal, i32 0, i32 1, !dbg !545
  store i32 %3, ptr %4, align 8, !dbg !545
  %5 = getelementptr inbounds nuw %"record.std.core:String", ptr %string.literal, i32 0, i32 2, !dbg !545
  store i32 33, ptr %5, align 4, !dbg !545
  call void @_CNat13StringBuilder6appendHRNat6StringE(ptr noalias writable sret(%Unit.Type) %call.sret, ptr addrspace(1) %call, ptr %string.literal, ptr @"std.core:StringBuilder.ti"), !dbg !545
  call void @_CNat13StringBuilder6appendHl(ptr noalias writable sret(%Unit.Type) %call.sret, ptr addrspace(1) %call, i64 %rangeStep, ptr @"std.core:StringBuilder.ti"), !dbg !546
  %6 = call ptr addrspace(1) @llvm.cj.gcread.static.ref(ptr @.cjstring.backing), !dbg !547
  %7 = getelementptr inbounds nuw %"record.std.core:String", ptr %string.literal2, i32 0, i32 0, !dbg !547
  store ptr addrspace(1) %6, ptr %7, align 8, !dbg !547
  %8 = load i32, ptr getelementptr inbounds nuw (%"record.std.core:String", ptr @"$const_cjstring.eQR+XJ4ePVG", i32 0, i32 1), align 1, !dbg !547
  %9 = getelementptr inbounds nuw %"record.std.core:String", ptr %string.literal2, i32 0, i32 1, !dbg !547
  store i32 %8, ptr %9, align 8, !dbg !547
  %10 = getelementptr inbounds nuw %"record.std.core:String", ptr %string.literal2, i32 0, i32 2, !dbg !547
  store i32 2, ptr %10, align 4, !dbg !547
  call void @_CNat13StringBuilder6appendHRNat6StringE(ptr noalias writable sret(%Unit.Type) %call.sret, ptr addrspace(1) %call, ptr %string.literal2, ptr @"std.core:StringBuilder.ti"), !dbg !547
  call void @_CNat13StringBuilder8toStringHv(ptr noalias writable sret(%"record.std.core:String") %0, ptr addrspace(1) %call, ptr @"std.core:StringBuilder.ti"), !dbg !544
  ret void, !dbg !548
}

define available_externally nonnull align 8 dereferenceable(64) ptr addrspace(1) @"_CNat24IllegalArgumentException6<init>HRNat6StringE"(ptr addrspace(1) noalias nonnull align 8 dereferenceable(64) %this, ptr noalias readonly captures(none) %message, ptr %outerTI) #12 gc "cangjie" !dbg !549 !cj.param.layouts !472 !LinkageType !462 {
allocas:
  %alloca = alloca ptr addrspace(1), align 8
  store ptr addrspace(1) null, ptr %alloca, align 8
  br label %bb0

bb0:                                              ; preds = %allocas
  store ptr addrspace(1) null, ptr %alloca, align 8, !dbg !551
  store ptr addrspace(1) %this, ptr %alloca, align 8
  %call = call ptr addrspace(1) @"_CNat9Exception6<init>HRNat6StringE"(ptr addrspace(1) %this, ptr %message, ptr @"std.core:Exception.ti"), !dbg !552
  store ptr addrspace(1) %call, ptr %alloca, align 8
  %0 = load ptr addrspace(1), ptr %alloca, align 8, !dbg !551
  ret ptr addrspace(1) %0, !dbg !551
}

define internal void @_CNat5ArrayIhE9normalizeHRNat5RangeIlE(ptr noalias writable sret(%"Tuple<Int64,Int64>") %0, ptr noalias readonly captures(none) dereferenceable(24) %this, ptr noalias readonly captures(none) %range, ptr %outerTI) #12 gc "cangjie" personality ptr @"__cj_personality_v0$" !dbg !553 !cj.param.layouts !529 {
allocas:
  %alloca = alloca i64, align 8
  %end = alloca i64, align 8
  %alloca3 = alloca i64, align 8
  %alloca7 = alloca i1, align 1
  %alloca9 = alloca i64, align 8
  %1 = alloca %"Tuple<Int64,Int64>", align 8
  br label %bb0

bb0:                                              ; preds = %allocas
  br label %bb1, !dbg !554

bb1:                                              ; preds = %bb0
  %field = getelementptr inbounds nuw %"record.std.core:Range<Int64>", ptr %range, i32 0, i32 3, !dbg !555
  %2 = load i1, ptr %field, align 1, !dbg !555
  br i1 %2, label %bb3, label %bb4, !dbg !556

bb3:                                              ; preds = %bb1
  %field1 = getelementptr inbounds nuw %"record.std.core:Range<Int64>", ptr %range, i32 0, i32 0, !dbg !557
  %3 = load i64, ptr %field1, align 1, !dbg !557
  store i64 %3, ptr %alloca, align 8, !dbg !556
  br label %bb2, !dbg !554

bb2:                                              ; preds = %bb4, %bb3
  %4 = load i64, ptr %alloca, align 8, !dbg !556
  %field4 = getelementptr inbounds nuw %"record.std.core:Range<Int64>", ptr %range, i32 0, i32 4, !dbg !558
  %5 = load i1, ptr %field4, align 1, !dbg !558
  br i1 %5, label %bb6, label %bb7, !dbg !559

bb6:                                              ; preds = %bb2
  %field5 = getelementptr inbounds nuw %"record.std.core:Range<Int64>", ptr %range, i32 0, i32 1, !dbg !560
  %6 = load i64, ptr %field5, align 1, !dbg !560
  store i64 %6, ptr %alloca3, align 8, !dbg !559
  br label %bb5, !dbg !554

bb5:                                              ; preds = %bb7, %bb6
  %7 = load i64, ptr %alloca3, align 8, !dbg !559
  store i64 %7, ptr %end, align 8, !dbg !561
  %field6 = getelementptr inbounds nuw %"record.std.core:Range<Int64>", ptr %range, i32 0, i32 5, !dbg !562
  %8 = load i1, ptr %field6, align 1, !dbg !562
  br i1 %8, label %bb8, label %bb9, !dbg !562

bb8:                                              ; preds = %bb5
  %field8 = getelementptr inbounds nuw %"record.std.core:Range<Int64>", ptr %range, i32 0, i32 4, !dbg !563
  %9 = load i1, ptr %field8, align 1, !dbg !563
  store i1 %9, ptr %alloca7, align 1, !dbg !563
  br label %bb10, !dbg !562

bb10:                                             ; preds = %bb9, %bb8
  %10 = load i1, ptr %alloca7, align 1, !dbg !562
  br i1 %10, label %bb12, label %bb11, !dbg !564

bb12:                                             ; preds = %bb10
  %field10 = getelementptr inbounds nuw %"record.std.core:Range<Int64>", ptr %range, i32 0, i32 2, !dbg !565
  %11 = load i64, ptr %field10, align 1, !dbg !565
  %GT = icmp sgt i64 %11, 0, !dbg !565
  br i1 %GT, label %bb14, label %bb15, !dbg !566

bb14:                                             ; preds = %bb12
  store i64 1, ptr %alloca9, align 8, !dbg !566
  br label %bb13, !dbg !554

bb13:                                             ; preds = %bb15, %bb14
  %12 = load i64, ptr %alloca9, align 8, !dbg !566
  %Add = add i64 %7, %12, !dbg !567
  store i64 %Add, ptr %end, align 8
  br label %bb11, !dbg !554

bb11:                                             ; preds = %bb13, %bb10
  %13 = load i64, ptr %end, align 8, !dbg !568
  %14 = getelementptr inbounds nuw %"Tuple<Int64,Int64>", ptr %1, i32 0, i32 0, !dbg !569
  store i64 %4, ptr %14, align 8, !dbg !569
  %15 = getelementptr inbounds nuw %"Tuple<Int64,Int64>", ptr %1, i32 0, i32 1, !dbg !569
  store i64 %13, ptr %15, align 8, !dbg !569
  call void @llvm.cj.copy.no.ref.struct.i64(ptr %0, ptr %1, i64 16), !AggType !75
  ret void, !dbg !554

bb15:                                             ; preds = %bb12
  store i64 -1, ptr %alloca9, align 8, !dbg !566
  br label %bb13, !dbg !554

bb9:                                              ; preds = %bb5
  store i1 false, ptr %alloca7, align 1, !dbg !562
  br label %bb10, !dbg !562

bb7:                                              ; preds = %bb2
  %field11 = getelementptr inbounds nuw %"record.std.core:Array<T>", ptr %this, i32 0, i32 2, !dbg !570
  %16 = load i64, ptr %field11, align 1, !dbg !570, !range !447
  store i64 %16, ptr %alloca3, align 8, !dbg !559
  br label %bb5, !dbg !554

bb4:                                              ; preds = %bb1
  store i64 0, ptr %alloca, align 8, !dbg !556
  br label %bb2, !dbg !554
}

define internal noundef i1 @_CNat5ArrayIhE7isLegalHll(ptr noalias readonly captures(none) dereferenceable(24) %this, i64 noundef %start_, i64 noundef %end_, ptr %outerTI) #12 gc "cangjie" personality ptr @"__cj_personality_v0$" !dbg !571 !cj.param.layouts !572 {
allocas:
  %alloca = alloca i1, align 1
  %alloca1 = alloca i1, align 1
  %alloca3 = alloca i1, align 1
  br label %bb0

bb0:                                              ; preds = %allocas
  br label %bb1, !dbg !573

bb1:                                              ; preds = %bb0
  %LE = icmp sle i64 0, %start_, !dbg !574
  br i1 %LE, label %bb2, label %bb3, !dbg !574

bb2:                                              ; preds = %bb1
  %LE2 = icmp sle i64 %start_, %end_, !dbg !575
  store i1 %LE2, ptr %alloca1, align 1, !dbg !575
  br label %bb4, !dbg !574

bb4:                                              ; preds = %bb3, %bb2
  %0 = load i1, ptr %alloca1, align 1, !dbg !574
  br i1 %0, label %bb5, label %bb6, !dbg !574

bb5:                                              ; preds = %bb4
  %field = getelementptr inbounds nuw %"record.std.core:Array<T>", ptr %this, i32 0, i32 2, !dbg !576
  %1 = load i64, ptr %field, align 1, !dbg !576, !range !447
  %LE4 = icmp sle i64 %end_, %1, !dbg !577
  store i1 %LE4, ptr %alloca3, align 1, !dbg !577
  br label %bb7, !dbg !574

bb7:                                              ; preds = %bb6, %bb5
  %2 = load i1, ptr %alloca3, align 1, !dbg !574
  store i1 %2, ptr %alloca, align 1
  %3 = load i1, ptr %alloca, align 1, !dbg !573
  ret i1 %3, !dbg !573

bb6:                                              ; preds = %bb4
  store i1 false, ptr %alloca3, align 1, !dbg !574
  br label %bb7, !dbg !574

bb3:                                              ; preds = %bb1
  store i1 false, ptr %alloca1, align 1, !dbg !574
  br label %bb4, !dbg !574
}

define available_externally void @"_CNatUarray$37arrayRangeOutOfBoundsExceptionMessageHllllbbb"(ptr noalias writable sret(%"record.std.core:String") %0, i64 noundef %arraySize, i64 noundef %start, i64 noundef %end, i64 noundef %step, i1 noundef %hasStart, i1 noundef %hasEnd, i1 noundef %isClosed) #12 gc "cangjie" !dbg !578 !LinkageType !462 {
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
  %class.alloc = call noalias ptr addrspace(1) @llvm.cj.malloc.object(ptr @"std.core:StringBuilder.ti", i32 32), !dbg !579
  %call = call ptr addrspace(1) @"_CNat13StringBuilder6<init>Hl"(ptr addrspace(1) %class.alloc, i64 97, ptr @"std.core:StringBuilder.ti"), !dbg !579
  %1 = call ptr addrspace(1) @llvm.cj.gcread.static.ref(ptr @.cjstring.backing), !dbg !580
  %2 = getelementptr inbounds nuw %"record.std.core:String", ptr %string.literal, i32 0, i32 0, !dbg !580
  store ptr addrspace(1) %1, ptr %2, align 8, !dbg !580
  %3 = load i32, ptr getelementptr inbounds nuw (%"record.std.core:String", ptr @"$const_cjstring.dC1+0h8dotQ", i32 0, i32 1), align 1, !dbg !580
  %4 = getelementptr inbounds nuw %"record.std.core:String", ptr %string.literal, i32 0, i32 1, !dbg !580
  store i32 %3, ptr %4, align 8, !dbg !580
  %5 = getelementptr inbounds nuw %"record.std.core:String", ptr %string.literal, i32 0, i32 2, !dbg !580
  store i32 31, ptr %5, align 4, !dbg !580
  call void @_CNat13StringBuilder6appendHRNat6StringE(ptr noalias writable sret(%Unit.Type) %call.sret, ptr addrspace(1) %call, ptr %string.literal, ptr @"std.core:StringBuilder.ti"), !dbg !580
  call void @"_CNatUarray$13rangeToStringHllllbbb"(ptr noalias writable sret(%"record.std.core:String") %call.sret1, i64 %arraySize, i64 %start, i64 %end, i64 %step, i1 %hasStart, i1 %hasEnd, i1 %isClosed), !dbg !581
  call void @_CNat13StringBuilder6appendHRNat6StringE(ptr noalias writable sret(%Unit.Type) %call.sret, ptr addrspace(1) %call, ptr %call.sret1, ptr @"std.core:StringBuilder.ti"), !dbg !582
  %6 = call ptr addrspace(1) @llvm.cj.gcread.static.ref(ptr @.cjstring.backing), !dbg !583
  %7 = getelementptr inbounds nuw %"record.std.core:String", ptr %string.literal3, i32 0, i32 0, !dbg !583
  store ptr addrspace(1) %6, ptr %7, align 8, !dbg !583
  %8 = load i32, ptr getelementptr inbounds nuw (%"record.std.core:String", ptr @"$const_cjstring.2SRLaC8vdDF", i32 0, i32 1), align 1, !dbg !583
  %9 = getelementptr inbounds nuw %"record.std.core:String", ptr %string.literal3, i32 0, i32 1, !dbg !583
  store i32 %8, ptr %9, align 8, !dbg !583
  %10 = getelementptr inbounds nuw %"record.std.core:String", ptr %string.literal3, i32 0, i32 2, !dbg !583
  store i32 22, ptr %10, align 4, !dbg !583
  call void @_CNat13StringBuilder6appendHRNat6StringE(ptr noalias writable sret(%Unit.Type) %call.sret, ptr addrspace(1) %call, ptr %string.literal3, ptr @"std.core:StringBuilder.ti"), !dbg !583
  call void @_CNat13StringBuilder6appendHl(ptr noalias writable sret(%Unit.Type) %call.sret, ptr addrspace(1) %call, i64 %arraySize, ptr @"std.core:StringBuilder.ti"), !dbg !584
  %11 = call ptr addrspace(1) @llvm.cj.gcread.static.ref(ptr @.cjstring.backing), !dbg !585
  %12 = getelementptr inbounds nuw %"record.std.core:String", ptr %string.literal6, i32 0, i32 0, !dbg !585
  store ptr addrspace(1) %11, ptr %12, align 8, !dbg !585
  %13 = load i32, ptr getelementptr inbounds nuw (%"record.std.core:String", ptr @"$const_cjstring.eQR+XJ4ePVG", i32 0, i32 1), align 1, !dbg !585
  %14 = getelementptr inbounds nuw %"record.std.core:String", ptr %string.literal6, i32 0, i32 1, !dbg !585
  store i32 %13, ptr %14, align 8, !dbg !585
  %15 = getelementptr inbounds nuw %"record.std.core:String", ptr %string.literal6, i32 0, i32 2, !dbg !585
  store i32 2, ptr %15, align 4, !dbg !585
  call void @_CNat13StringBuilder6appendHRNat6StringE(ptr noalias writable sret(%Unit.Type) %call.sret, ptr addrspace(1) %call, ptr %string.literal6, ptr @"std.core:StringBuilder.ti"), !dbg !585
  call void @_CNat13StringBuilder8toStringHv(ptr noalias writable sret(%"record.std.core:String") %0, ptr addrspace(1) %call, ptr @"std.core:StringBuilder.ti"), !dbg !579
  ret void, !dbg !586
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
define internal void @_CNat5ArrayIhE10rangeSliceHRNat5RangeIlEl.cold.raise.0(ptr noalias %0) #15 gc "cangjie" personality ptr @"__cj_personality_v0$" !dbg !587 !cj.param.layouts !588 {
allocas:
  %1 = alloca %"record.std.core:String", align 8
  call void @llvm.cj.memset.p0(ptr align 8 %1, i8 0, i64 16, i1 false)
  br label %bb3

bb3:                                              ; preds = %allocas
  %field1 = getelementptr inbounds nuw %"record.std.core:Range<Int64>", ptr %0, i32 0, i32 2, !dbg !589
  %2 = load i64, ptr %field1, align 1, !dbg !589
  call void @"_CNatUarray$37arrayInvalidRangeStepExceptionMessageHl"(ptr noalias writable sret(%"record.std.core:String") %1, i64 %2), !dbg !589
  %class.alloc = call noalias ptr addrspace(1) @llvm.cj.malloc.object(ptr @"std.core:IllegalArgumentException.ti", i32 56), !dbg !589
  %call = call ptr addrspace(1) @"_CNat24IllegalArgumentException6<init>HRNat6StringE"(ptr addrspace(1) %class.alloc, ptr %1, ptr @"std.core:IllegalArgumentException.ti"), !dbg !589
  call void @llvm.cj.throw.exception(ptr addrspace(1) %call) #35, !dbg !589
  unreachable, !dbg !589
}

; Function Attrs: cold minsize noinline noreturn optsize
define internal void @_CNat5ArrayIhE10rangeSliceHRNat5RangeIlEl.cold.raise.1(ptr noalias %0, ptr noalias %1) #15 gc "cangjie" personality ptr @"__cj_personality_v0$" !dbg !590 !cj.param.layouts !591 {
allocas:
  %2 = alloca %"record.std.core:String", align 8
  call void @llvm.cj.memset.p0(ptr align 8 %2, i8 0, i64 16, i1 false)
  br label %bb6

bb6:                                              ; preds = %allocas
  %field6 = getelementptr inbounds nuw %"record.std.core:Array<T>", ptr %0, i32 0, i32 2, !dbg !592
  %3 = load i64, ptr %field6, align 1, !dbg !592, !range !447
  %field7 = getelementptr inbounds nuw %"record.std.core:Range<Int64>", ptr %1, i32 0, i32 0, !dbg !592
  %4 = load i64, ptr %field7, align 1, !dbg !592
  %field8 = getelementptr inbounds nuw %"record.std.core:Range<Int64>", ptr %1, i32 0, i32 1, !dbg !592
  %5 = load i64, ptr %field8, align 1, !dbg !592
  %field9 = getelementptr inbounds nuw %"record.std.core:Range<Int64>", ptr %1, i32 0, i32 2, !dbg !592
  %6 = load i64, ptr %field9, align 1, !dbg !592
  %field10 = getelementptr inbounds nuw %"record.std.core:Range<Int64>", ptr %1, i32 0, i32 3, !dbg !592
  %7 = load i1, ptr %field10, align 1, !dbg !592
  %field11 = getelementptr inbounds nuw %"record.std.core:Range<Int64>", ptr %1, i32 0, i32 4, !dbg !592
  %8 = load i1, ptr %field11, align 1, !dbg !592
  %field12 = getelementptr inbounds nuw %"record.std.core:Range<Int64>", ptr %1, i32 0, i32 5, !dbg !592
  %9 = load i1, ptr %field12, align 1, !dbg !592
  call void @"_CNatUarray$37arrayRangeOutOfBoundsExceptionMessageHllllbbb"(ptr noalias writable sret(%"record.std.core:String") %2, i64 %3, i64 %4, i64 %5, i64 %6, i1 %7, i1 %8, i1 %9), !dbg !592
  %class.alloc14 = call noalias ptr addrspace(1) @llvm.cj.malloc.object(ptr @"std.core:IndexOutOfBoundsException.ti", i32 56), !dbg !592
  %call15 = call ptr addrspace(1) @"_CNat25IndexOutOfBoundsException6<init>HRNat6StringE"(ptr addrspace(1) %class.alloc14, ptr %2, ptr @"std.core:IndexOutOfBoundsException.ti"), !dbg !592
  call void @llvm.cj.throw.exception(ptr addrspace(1) %call15) #35, !dbg !592
  unreachable, !dbg !592
}

define internal void @"_CNat5ArrayIhE6<init>Hv"(ptr addrspace(1) noalias %this, ptr addrspace(1) %"$BP", ptr %outerTI) #13 gc "cangjie" personality ptr @"__cj_personality_v0$" !dbg !593 {
bb0:
  br label %bb1, !dbg !594

bb1:                                              ; preds = %bb0
  %store.elem.addr = getelementptr inbounds nuw %"record.std.core:Array<T>", ptr addrspace(1) %this, i32 0, i32 1, !dbg !595
  store i64 0, ptr addrspace(1) %store.elem.addr, align 1, !dbg !595
  %rawarray = call noalias ptr addrspace(1) @llvm.cj.malloc.array(ptr @"RawArray<UInt8>.ti", i64 0, i64 1), !dbg !596
  %store.elem.addr1 = getelementptr inbounds nuw %"record.std.core:Array<T>", ptr addrspace(1) %this, i32 0, i32 0, !dbg !597
  call void (ptr addrspace(1), ptr addrspace(1), ptr addrspace(1), ...) @llvm.cj.gcwrite.ref(ptr addrspace(1) %rawarray, ptr addrspace(1) %"$BP", ptr addrspace(1) %store.elem.addr1, i32 1), !dbg !597
  %store.elem.addr2 = getelementptr inbounds nuw %"record.std.core:Array<T>", ptr addrspace(1) %this, i32 0, i32 2, !dbg !598
  store i64 0, ptr addrspace(1) %store.elem.addr2, align 1, !dbg !598
  ret void, !dbg !594
}

; Function Attrs: inlinehint
define internal void @_CNat5ArrayIhE6copyToHRNatY1_IhElll(ptr noalias writable sret(%Unit.Type) %0, ptr noalias readonly captures(none) dereferenceable(24) %this, ptr noalias readonly captures(none) dereferenceable(24) %dst, i64 noundef %srcStart, i64 noundef %dstStart, i64 noundef %copyLen, ptr %outerTI) #14 gc "cangjie" personality ptr @"__cj_personality_v0$" !dbg !599 !cj.param.layouts !600 {
allocas:
  %call.sret = alloca %"record.std.core:String", align 8
  call void @llvm.cj.memset.p0(ptr align 8 %call.sret, i8 0, i64 16, i1 false)
  %alloca = alloca i1, align 1
  %call.sret4 = alloca %"record.std.core:String", align 8
  call void @llvm.cj.memset.p0(ptr align 8 %call.sret4, i8 0, i64 16, i1 false)
  %call.sret8 = alloca %"record.std.core:String", align 8
  call void @llvm.cj.memset.p0(ptr align 8 %call.sret8, i8 0, i64 16, i1 false)
  %call.sret14 = alloca %"record.std.core:String", align 8
  call void @llvm.cj.memset.p0(ptr align 8 %call.sret14, i8 0, i64 16, i1 false)
  %alloca18 = alloca i1, align 1
  %call.sret21 = alloca %"record.std.core:String", align 8
  call void @llvm.cj.memset.p0(ptr align 8 %call.sret21, i8 0, i64 16, i1 false)
  br label %bb0

bb0:                                              ; preds = %allocas
  %Equal = icmp eq i64 %copyLen, 0, !dbg !601
  br i1 %Equal, label %bb3, label %bb2, !dbg !602

bb3:                                              ; preds = %bb0
  ret void, !dbg !603

bb2:                                              ; preds = %bb0
  %LT = icmp slt i64 %copyLen, 0, !dbg !604
  br i1 %LT, label %cold.raise, label %bb5, !dbg !605, !prof !234

cold.raise:                                       ; preds = %bb2
  call void @_CNat5ArrayIhE6copyToHRNatY1_IhElll.cold.raise.0(i64 %copyLen), !dbg !606
  unreachable

bb5:                                              ; preds = %bb2
  %LT3 = icmp slt i64 %srcStart, 0, !dbg !607
  br i1 %LT3, label %bb8, label %bb9, !dbg !607

bb8:                                              ; preds = %bb5
  store i1 true, ptr %alloca, align 1, !dbg !607
  br label %bb10, !dbg !607

bb10:                                             ; preds = %bb9, %bb8
  %1 = load i1, ptr %alloca, align 1, !dbg !607
  br i1 %1, label %cold.raise51, label %bb11, !dbg !608, !prof !234

cold.raise51:                                     ; preds = %bb10
  call void @_CNat5ArrayIhE6copyToHRNatY1_IhElll.cold.raise.1(i64 %srcStart, i64 %dstStart), !dbg !609
  unreachable

bb11:                                             ; preds = %bb10
  %field = getelementptr inbounds nuw %"record.std.core:Array<T>", ptr %this, i32 0, i32 2, !dbg !610
  %2 = load i64, ptr %field, align 1, !dbg !610, !range !447
  %GE = icmp sge i64 %srcStart, %2, !dbg !611
  br i1 %GE, label %cold.raise52, label %bb01, !dbg !612, !prof !234

cold.raise52:                                     ; preds = %bb11
  call void @_CNat5ArrayIhE6copyToHRNatY1_IhElll.cold.raise.2(ptr %this, i64 %srcStart), !dbg !613
  unreachable

bb01:                                             ; preds = %bb11
  %field11 = getelementptr inbounds nuw %"record.std.core:Array<T>", ptr %dst, i32 0, i32 2, !dbg !614
  %3 = load i64, ptr %field11, align 1, !dbg !614, !range !447
  %GE12 = icmp sge i64 %dstStart, %3, !dbg !615
  br i1 %GE12, label %cold.raise53, label %bb17, !dbg !616, !prof !234

cold.raise53:                                     ; preds = %bb01
  call void @_CNat5ArrayIhE6copyToHRNatY1_IhElll.cold.raise.3(ptr %dst, i64 %dstStart), !dbg !617
  unreachable

bb17:                                             ; preds = %bb01
  %field17 = getelementptr inbounds nuw %"record.std.core:Array<T>", ptr %this, i32 0, i32 2, !dbg !618
  %4 = load i64, ptr %field17, align 1, !dbg !618, !range !447
  %sub.overflow = call { i64, i1 } @llvm.ssub.with.overflow.i64(i64 %4, i64 %srcStart), !dbg !618
  %5 = extractvalue { i64, i1 } %sub.overflow, 1, !dbg !618
  %6 = call i1 @llvm.expect.i1(i1 %5, i1 false), !dbg !618
  br i1 %6, label %overflow, label %normal, !dbg !618, !prof !234

normal:                                           ; preds = %bb17
  %7 = extractvalue { i64, i1 } %sub.overflow, 0, !dbg !618
  %GT = icmp sgt i64 %copyLen, %7, !dbg !619
  br i1 %GT, label %bb20, label %bb02, !dbg !619

overflow:                                         ; preds = %bb17
  call void @"rt$CreateOverflowException_msg.cold.$const_cjstring.7wrqXNUnPzv"(), !dbg !618
  unreachable, !dbg !618

bb20:                                             ; preds = %normal
  store i1 true, ptr %alloca18, align 1, !dbg !619
  br label %bb22, !dbg !619

bb22:                                             ; preds = %normal47, %bb20
  %8 = load i1, ptr %alloca18, align 1, !dbg !619
  br i1 %8, label %cold.raise54, label %bb23, !dbg !620, !prof !234

cold.raise54:                                     ; preds = %bb22
  call void @_CNat5ArrayIhE6copyToHRNatY1_IhElll.cold.raise.4(ptr %this, ptr %dst, i64 %copyLen, i64 %srcStart, i64 %dstStart), !dbg !621
  unreachable

bb23:                                             ; preds = %bb22
  %Equal24 = icmp eq i64 %copyLen, 1, !dbg !622
  br i1 %Equal24, label %bb27, label %bb26, !dbg !623

bb27:                                             ; preds = %bb23
  %field25 = getelementptr inbounds nuw %"record.std.core:Array<T>", ptr %dst, i32 0, i32 0, !dbg !624
  %9 = load ptr addrspace(1), ptr %field25, align 1, !dbg !624
  %field26 = getelementptr inbounds nuw %"record.std.core:Array<T>", ptr %dst, i32 0, i32 1, !dbg !625
  %10 = load i64, ptr %field26, align 1, !dbg !625, !range !447
  %add.overflow = call { i64, i1 } @llvm.sadd.with.overflow.i64(i64 %10, i64 %dstStart), !dbg !625
  %11 = extractvalue { i64, i1 } %add.overflow, 1, !dbg !625
  %12 = call i1 @llvm.expect.i1(i1 %11, i1 false), !dbg !625
  br i1 %12, label %overflow28, label %normal27, !dbg !625, !prof !234

normal27:                                         ; preds = %bb27
  %13 = extractvalue { i64, i1 } %add.overflow, 0, !dbg !625
  %field29 = getelementptr inbounds nuw %"record.std.core:Array<T>", ptr %this, i32 0, i32 0, !dbg !626
  %14 = load ptr addrspace(1), ptr %field29, align 1, !dbg !626
  %field30 = getelementptr inbounds nuw %"record.std.core:Array<T>", ptr %this, i32 0, i32 1, !dbg !627
  %15 = load i64, ptr %field30, align 1, !dbg !627, !range !447
  %add.overflow31 = call { i64, i1 } @llvm.sadd.with.overflow.i64(i64 %15, i64 %srcStart), !dbg !627
  %16 = extractvalue { i64, i1 } %add.overflow31, 1, !dbg !627
  %17 = call i1 @llvm.expect.i1(i1 %16, i1 false), !dbg !627
  br i1 %17, label %overflow33, label %normal32, !dbg !627, !prof !234

normal32:                                         ; preds = %normal27
  %18 = extractvalue { i64, i1 } %add.overflow31, 0, !dbg !627
  %19 = getelementptr inbounds ptr, ptr addrspace(1) %14, i32 1, !dbg !628
  %arr.idx.get.gep = getelementptr inbounds %ArrayLayout.UInt8, ptr addrspace(1) %19, i32 0, i32 1, i64 %18, !dbg !628
  %arr.idx.get = load i8, ptr addrspace(1) %arr.idx.get.gep, align 1, !dbg !628
  %20 = getelementptr inbounds ptr, ptr addrspace(1) %9, i32 1, !dbg !629
  %arr.idx.get.gep34 = getelementptr inbounds %ArrayLayout.UInt8, ptr addrspace(1) %20, i32 0, i32 1, i64 %13, !dbg !629
  store i8 %arr.idx.get, ptr addrspace(1) %arr.idx.get.gep34, align 1, !dbg !629
  ret void, !dbg !603

overflow33:                                       ; preds = %normal27
  call void @"rt$CreateOverflowException_msg.cold.$const_cjstring.ciQh56PO1Hn"(), !dbg !627
  unreachable, !dbg !627

overflow28:                                       ; preds = %bb27
  call void @"rt$CreateOverflowException_msg.cold.$const_cjstring.ciQh56PO1Hn"(), !dbg !625
  unreachable, !dbg !625

bb26:                                             ; preds = %bb23
  %field35 = getelementptr inbounds nuw %"record.std.core:Array<T>", ptr %this, i32 0, i32 0, !dbg !630
  %21 = load ptr addrspace(1), ptr %field35, align 1, !dbg !630
  %field36 = getelementptr inbounds nuw %"record.std.core:Array<T>", ptr %dst, i32 0, i32 0, !dbg !631
  %22 = load ptr addrspace(1), ptr %field36, align 1, !dbg !631
  %field37 = getelementptr inbounds nuw %"record.std.core:Array<T>", ptr %this, i32 0, i32 1, !dbg !632
  %23 = load i64, ptr %field37, align 1, !dbg !632, !range !447
  %add.overflow38 = call { i64, i1 } @llvm.sadd.with.overflow.i64(i64 %23, i64 %srcStart), !dbg !632
  %24 = extractvalue { i64, i1 } %add.overflow38, 1, !dbg !632
  %25 = call i1 @llvm.expect.i1(i1 %24, i1 false), !dbg !632
  br i1 %25, label %overflow40, label %normal39, !dbg !632, !prof !234

normal39:                                         ; preds = %bb26
  %26 = extractvalue { i64, i1 } %add.overflow38, 0, !dbg !632
  %field41 = getelementptr inbounds nuw %"record.std.core:Array<T>", ptr %dst, i32 0, i32 1, !dbg !633
  %27 = load i64, ptr %field41, align 1, !dbg !633, !range !447
  %add.overflow42 = call { i64, i1 } @llvm.sadd.with.overflow.i64(i64 %27, i64 %dstStart), !dbg !633
  %28 = extractvalue { i64, i1 } %add.overflow42, 1, !dbg !633
  %29 = call i1 @llvm.expect.i1(i1 %28, i1 false), !dbg !633
  br i1 %29, label %overflow44, label %normal43, !dbg !633, !prof !234

normal43:                                         ; preds = %normal39
  %30 = extractvalue { i64, i1 } %add.overflow42, 0, !dbg !633
  %arr.data.len = mul i64 %copyLen, 1, !dbg !634
  %31 = getelementptr ptr, ptr addrspace(1) %21, i32 1, !dbg !634
  %src.arr.data = getelementptr inbounds nuw %ArrayLayout.UInt8, ptr addrspace(1) %31, i32 0, i32 1, !dbg !634
  %32 = getelementptr ptr, ptr addrspace(1) %22, i32 1, !dbg !634
  %dst.arr.data = getelementptr inbounds nuw %ArrayLayout.UInt8, ptr addrspace(1) %32, i32 0, i32 1, !dbg !634
  %src.arr.elem = getelementptr inbounds i8, ptr addrspace(1) %src.arr.data, i64 %26, !dbg !634
  %dst.arr.elem = getelementptr inbounds i8, ptr addrspace(1) %dst.arr.data, i64 %30, !dbg !634
  call void @llvm.memmove.p1.p1.i64(ptr addrspace(1) align 1 %dst.arr.elem, ptr addrspace(1) align 1 %src.arr.elem, i64 %arr.data.len, i1 false), !dbg !634
  ret void, !dbg !603

overflow44:                                       ; preds = %normal39
  call void @"rt$CreateOverflowException_msg.cold.$const_cjstring.ciQh56PO1Hn"(), !dbg !633
  unreachable, !dbg !633

overflow40:                                       ; preds = %bb26
  call void @"rt$CreateOverflowException_msg.cold.$const_cjstring.ciQh56PO1Hn"(), !dbg !632
  unreachable, !dbg !632

bb02:                                             ; preds = %normal
  %field45 = getelementptr inbounds nuw %"record.std.core:Array<T>", ptr %dst, i32 0, i32 2, !dbg !635
  %33 = load i64, ptr %field45, align 1, !dbg !635, !range !447
  %sub.overflow46 = call { i64, i1 } @llvm.ssub.with.overflow.i64(i64 %33, i64 %dstStart), !dbg !635
  %34 = extractvalue { i64, i1 } %sub.overflow46, 1, !dbg !635
  %35 = call i1 @llvm.expect.i1(i1 %34, i1 false), !dbg !635
  br i1 %35, label %overflow48, label %normal47, !dbg !635, !prof !234

normal47:                                         ; preds = %bb02
  %36 = extractvalue { i64, i1 } %sub.overflow46, 0, !dbg !635
  %GT49 = icmp sgt i64 %copyLen, %36, !dbg !636
  store i1 %GT49, ptr %alloca18, align 1, !dbg !636
  br label %bb22, !dbg !636

overflow48:                                       ; preds = %bb02
  call void @"rt$CreateOverflowException_msg.cold.$const_cjstring.7wrqXNUnPzv"(), !dbg !635
  unreachable, !dbg !635

bb9:                                              ; preds = %bb5
  %LT50 = icmp slt i64 %dstStart, 0, !dbg !637
  store i1 %LT50, ptr %alloca, align 1, !dbg !637
  br label %bb10, !dbg !637
}

declare void @"_CNatUarray$38arrayCopyInvalidLengthExceptionMessageHl"(ptr noalias writable sret(%"record.std.core:String"), i64 noundef) #12 gc "cangjie"

declare void @"_CNatUarray$38arrayCopyNegativeIndexExceptionMessageHll"(ptr noalias writable sret(%"record.std.core:String"), i64 noundef, i64 noundef) #12 gc "cangjie"

declare void @"_CNatUarray$36arrayCopySourceIndexExceptionMessageHll"(ptr noalias writable sret(%"record.std.core:String"), i64 noundef, i64 noundef) #12 gc "cangjie"

define internal noundef i64 @_CNatXRNat5ArrayIhE4sizepgHv(ptr noalias readonly captures(none) dereferenceable(24) %this, ptr %outerTI) #12 gc "cangjie" personality ptr @"__cj_personality_v0$" !dbg !638 !cj.param.layouts !572 {
allocas:
  %alloca = alloca i64, align 8
  br label %bb0

bb0:                                              ; preds = %allocas
  %field = getelementptr inbounds nuw %"record.std.core:Array<T>", ptr %this, i32 0, i32 2, !dbg !639
  %0 = load i64, ptr %field, align 1, !dbg !639, !range !447
  store i64 %0, ptr %alloca, align 8
  %1 = load i64, ptr %alloca, align 8, !dbg !640
  ret i64 %1, !dbg !640
}

declare void @"_CNatUarray$41arrayCopyDestinationIndexExceptionMessageHll"(ptr noalias writable sret(%"record.std.core:String"), i64 noundef, i64 noundef) #12 gc "cangjie"

declare void @"_CNatUarray$42arrayCopyLengthOutOfBoundsExceptionMessageHlllll"(ptr noalias writable sret(%"record.std.core:String"), i64 noundef, i64 noundef, i64 noundef, i64 noundef, i64 noundef) #12 gc "cangjie"

; Function Attrs: nocallback nofree nosync nounwind willreturn memory(argmem: readwrite)
declare void @llvm.memmove.p1.p1.i64(ptr addrspace(1) writeonly captures(none), ptr addrspace(1) readonly captures(none), i64, i1 immarg) #23

; Function Attrs: cold minsize noinline noreturn optsize
define internal void @_CNat5ArrayIhE6copyToHRNatY1_IhElll.cold.raise.0(i64 %0) #15 gc "cangjie" personality ptr @"__cj_personality_v0$" !dbg !641 {
allocas:
  %1 = alloca %"record.std.core:String", align 8
  call void @llvm.cj.memset.p0(ptr align 8 %1, i8 0, i64 16, i1 false)
  br label %bb6

bb6:                                              ; preds = %allocas
  call void @"_CNatUarray$38arrayCopyInvalidLengthExceptionMessageHl"(ptr noalias writable sret(%"record.std.core:String") %1, i64 %0), !dbg !642
  %class.alloc = call noalias ptr addrspace(1) @llvm.cj.malloc.object(ptr @"std.core:IllegalArgumentException.ti", i32 56), !dbg !642
  %call = call ptr addrspace(1) @"_CNat24IllegalArgumentException6<init>HRNat6StringE"(ptr addrspace(1) %class.alloc, ptr %1, ptr @"std.core:IllegalArgumentException.ti"), !dbg !642
  call void @llvm.cj.throw.exception(ptr addrspace(1) %call) #35, !dbg !642
  unreachable, !dbg !642
}

; Function Attrs: cold minsize noinline noreturn optsize
define internal void @_CNat5ArrayIhE6copyToHRNatY1_IhElll.cold.raise.1(i64 %0, i64 %1) #15 gc "cangjie" personality ptr @"__cj_personality_v0$" !dbg !643 {
allocas:
  %2 = alloca %"record.std.core:String", align 8
  call void @llvm.cj.memset.p0(ptr align 8 %2, i8 0, i64 16, i1 false)
  br label %bb12

bb12:                                             ; preds = %allocas
  call void @"_CNatUarray$38arrayCopyNegativeIndexExceptionMessageHll"(ptr noalias writable sret(%"record.std.core:String") %2, i64 %0, i64 %1), !dbg !644
  %class.alloc5 = call noalias ptr addrspace(1) @llvm.cj.malloc.object(ptr @"std.core:IndexOutOfBoundsException.ti", i32 56), !dbg !644
  %call6 = call ptr addrspace(1) @"_CNat25IndexOutOfBoundsException6<init>HRNat6StringE"(ptr addrspace(1) %class.alloc5, ptr %2, ptr @"std.core:IndexOutOfBoundsException.ti"), !dbg !644
  call void @llvm.cj.throw.exception(ptr addrspace(1) %call6) #35, !dbg !644
  unreachable, !dbg !644
}

; Function Attrs: cold minsize noinline noreturn optsize
define internal void @_CNat5ArrayIhE6copyToHRNatY1_IhElll.cold.raise.2(ptr noalias %0, i64 %1) #15 gc "cangjie" personality ptr @"__cj_personality_v0$" !dbg !645 !cj.param.layouts !572 {
allocas:
  %2 = alloca %"record.std.core:String", align 8
  call void @llvm.cj.memset.p0(ptr align 8 %2, i8 0, i64 16, i1 false)
  br label %bb15

bb15:                                             ; preds = %allocas
  %field7 = getelementptr inbounds nuw %"record.std.core:Array<T>", ptr %0, i32 0, i32 2, !dbg !646
  %3 = load i64, ptr %field7, align 1, !dbg !646, !range !447
  call void @"_CNatUarray$36arrayCopySourceIndexExceptionMessageHll"(ptr noalias writable sret(%"record.std.core:String") %2, i64 %1, i64 %3), !dbg !646
  %class.alloc9 = call noalias ptr addrspace(1) @llvm.cj.malloc.object(ptr @"std.core:IndexOutOfBoundsException.ti", i32 56), !dbg !646
  %call10 = call ptr addrspace(1) @"_CNat25IndexOutOfBoundsException6<init>HRNat6StringE"(ptr addrspace(1) %class.alloc9, ptr %2, ptr @"std.core:IndexOutOfBoundsException.ti"), !dbg !646
  call void @llvm.cj.throw.exception(ptr addrspace(1) %call10) #35, !dbg !646
  unreachable, !dbg !646
}

; Function Attrs: cold minsize noinline noreturn optsize
define internal void @_CNat5ArrayIhE6copyToHRNatY1_IhElll.cold.raise.3(ptr noalias %0, i64 %1) #15 gc "cangjie" personality ptr @"__cj_personality_v0$" !dbg !647 !cj.param.layouts !572 {
allocas:
  %2 = alloca %"record.std.core:String", align 8
  call void @llvm.cj.memset.p0(ptr align 8 %2, i8 0, i64 16, i1 false)
  br label %bb18

bb18:                                             ; preds = %allocas
  %call13 = call i64 @_CNatXRNat5ArrayIhE4sizepgHv(ptr %0, ptr @"std.core:Array<UInt8>.ti"), !dbg !648
  call void @"_CNatUarray$41arrayCopyDestinationIndexExceptionMessageHll"(ptr noalias writable sret(%"record.std.core:String") %2, i64 %1, i64 %call13), !dbg !648
  %class.alloc15 = call noalias ptr addrspace(1) @llvm.cj.malloc.object(ptr @"std.core:IndexOutOfBoundsException.ti", i32 56), !dbg !648
  %call16 = call ptr addrspace(1) @"_CNat25IndexOutOfBoundsException6<init>HRNat6StringE"(ptr addrspace(1) %class.alloc15, ptr %2, ptr @"std.core:IndexOutOfBoundsException.ti"), !dbg !648
  call void @llvm.cj.throw.exception(ptr addrspace(1) %call16) #35, !dbg !648
  unreachable, !dbg !648
}

; Function Attrs: cold minsize noinline noreturn optsize
define internal void @_CNat5ArrayIhE6copyToHRNatY1_IhElll.cold.raise.4(ptr noalias %0, ptr noalias %1, i64 %2, i64 %3, i64 %4) #15 gc "cangjie" personality ptr @"__cj_personality_v0$" !dbg !649 !cj.param.layouts !650 {
allocas:
  %5 = alloca %"record.std.core:String", align 8
  call void @llvm.cj.memset.p0(ptr align 8 %5, i8 0, i64 16, i1 false)
  br label %bb24

bb24:                                             ; preds = %allocas
  %field19 = getelementptr inbounds nuw %"record.std.core:Array<T>", ptr %0, i32 0, i32 2, !dbg !651
  %6 = load i64, ptr %field19, align 1, !dbg !651, !range !447
  %call20 = call i64 @_CNatXRNat5ArrayIhE4sizepgHv(ptr %1, ptr @"std.core:Array<UInt8>.ti"), !dbg !651
  call void @"_CNatUarray$42arrayCopyLengthOutOfBoundsExceptionMessageHlllll"(ptr noalias writable sret(%"record.std.core:String") %5, i64 %2, i64 %6, i64 %3, i64 %call20, i64 %4), !dbg !651
  %class.alloc22 = call noalias ptr addrspace(1) @llvm.cj.malloc.object(ptr @"std.core:IndexOutOfBoundsException.ti", i32 56), !dbg !651
  %call23 = call ptr addrspace(1) @"_CNat25IndexOutOfBoundsException6<init>HRNat6StringE"(ptr addrspace(1) %class.alloc22, ptr %5, ptr @"std.core:IndexOutOfBoundsException.ti"), !dbg !651
  call void @llvm.cj.throw.exception(ptr addrspace(1) %call23) #35, !dbg !651
  unreachable, !dbg !651
}

define internal void @"_CNat5ArrayIlE6<init>Hv"(ptr addrspace(1) noalias %this, ptr addrspace(1) %"$BP", ptr %outerTI) #13 gc "cangjie" personality ptr @"__cj_personality_v0$" !dbg !652 {
bb0:
  br label %bb1, !dbg !653

bb1:                                              ; preds = %bb0
  %store.elem.addr = getelementptr inbounds nuw %"record.std.core:Array<T>", ptr addrspace(1) %this, i32 0, i32 1, !dbg !654
  store i64 0, ptr addrspace(1) %store.elem.addr, align 1, !dbg !654
  %rawarray = call noalias ptr addrspace(1) @llvm.cj.malloc.array(ptr @"RawArray<Int64>.ti", i64 0, i64 8), !dbg !655
  %store.elem.addr1 = getelementptr inbounds nuw %"record.std.core:Array<T>", ptr addrspace(1) %this, i32 0, i32 0, !dbg !656
  call void (ptr addrspace(1), ptr addrspace(1), ptr addrspace(1), ...) @llvm.cj.gcwrite.ref(ptr addrspace(1) %rawarray, ptr addrspace(1) %"$BP", ptr addrspace(1) %store.elem.addr1, i32 1), !dbg !656
  %store.elem.addr2 = getelementptr inbounds nuw %"record.std.core:Array<T>", ptr addrspace(1) %this, i32 0, i32 2, !dbg !657
  store i64 0, ptr addrspace(1) %store.elem.addr2, align 1, !dbg !657
  ret void, !dbg !653
}

; Function Attrs: inlinehint
define internal void @"_CNat5RangeIlE6<init>Hlllbbb$withoutTI"(ptr addrspace(1) noalias %this, ptr addrspace(1) %"$BP", i64 noundef %start, i64 noundef %end, i64 noundef %step, i1 noundef %hasStart, i1 noundef %hasEnd, i1 noundef %isClosed, ptr %outerTI) #24 gc "cangjie" personality ptr @"__cj_personality_v0$" !dbg !658 {
allocas:
  %string.literal = alloca %"record.std.core:String", align 8
  call void @llvm.cj.memset.p0(ptr align 8 %string.literal, i8 0, i64 16, i1 false)
  br label %bb0

bb0:                                              ; preds = %allocas
  br label %bb1, !dbg !659

bb1:                                              ; preds = %bb0
  %Equal = icmp eq i64 %step, 0, !dbg !660
  br i1 %Equal, label %cold.raise, label %bb2, !dbg !661, !prof !234

cold.raise:                                       ; preds = %bb1
  call void @"_CNat5RangeIlE6<init>Hlllbbb$withoutTI.cold.raise.0"(), !dbg !662
  unreachable

bb2:                                              ; preds = %bb1
  %store.elem.addr = getelementptr inbounds nuw %"record.std.core:Range<Int64>", ptr addrspace(1) %this, i32 0, i32 0, !dbg !663
  store i64 %start, ptr addrspace(1) %store.elem.addr, align 1, !dbg !663
  %store.elem.addr1 = getelementptr inbounds nuw %"record.std.core:Range<Int64>", ptr addrspace(1) %this, i32 0, i32 1, !dbg !664
  store i64 %end, ptr addrspace(1) %store.elem.addr1, align 1, !dbg !664
  %store.elem.addr2 = getelementptr inbounds nuw %"record.std.core:Range<Int64>", ptr addrspace(1) %this, i32 0, i32 2, !dbg !665
  store i64 %step, ptr addrspace(1) %store.elem.addr2, align 1, !dbg !665
  %store.elem.addr3 = getelementptr inbounds nuw %"record.std.core:Range<Int64>", ptr addrspace(1) %this, i32 0, i32 3, !dbg !666
  store i1 %hasStart, ptr addrspace(1) %store.elem.addr3, align 1, !dbg !666
  %store.elem.addr4 = getelementptr inbounds nuw %"record.std.core:Range<Int64>", ptr addrspace(1) %this, i32 0, i32 4, !dbg !667
  store i1 %hasEnd, ptr addrspace(1) %store.elem.addr4, align 1, !dbg !667
  %store.elem.addr5 = getelementptr inbounds nuw %"record.std.core:Range<Int64>", ptr addrspace(1) %this, i32 0, i32 5, !dbg !668
  store i1 %isClosed, ptr addrspace(1) %store.elem.addr5, align 1, !dbg !668
  ret void, !dbg !659
}

define internal void @"_CNat5RangeIlE6<init>Hlllbbb"(ptr addrspace(1) %this.withTI, i64 %0, i64 %1, i64 %2, i1 %3, i1 %4, i1 %5, ptr %6) #12 gc "cangjie" personality ptr @"__cj_personality_v0$" {
entry:
  %7 = getelementptr ptr, ptr addrspace(1) %this.withTI, i32 1
  call void @"_CNat5RangeIlE6<init>Hlllbbb$withoutTI"(ptr addrspace(1) %7, ptr addrspace(1) %this.withTI, i64 %0, i64 %1, i64 %2, i1 %3, i1 %4, i1 %5, ptr %6)
  ret void
}

; Function Attrs: cold minsize noinline noreturn optsize
define internal void @"_CNat5RangeIlE6<init>Hlllbbb$withoutTI.cold.raise.0"() #15 gc "cangjie" personality ptr @"__cj_personality_v0$" !dbg !669 {
allocas:
  %0 = alloca %"record.std.core:String", align 8
  call void @llvm.cj.memset.p0(ptr align 8 %0, i8 0, i64 16, i1 false)
  br label %bb3

bb3:                                              ; preds = %allocas
  %1 = call ptr addrspace(1) @llvm.cj.gcread.static.ref(ptr @.cjstring.backing), !dbg !670
  %2 = getelementptr inbounds nuw %"record.std.core:String", ptr %0, i32 0, i32 0, !dbg !670
  store ptr addrspace(1) %1, ptr %2, align 8, !dbg !670
  %3 = load i32, ptr getelementptr inbounds nuw (%"record.std.core:String", ptr @"$const_cjstring.6L74QkhzLlH", i32 0, i32 1), align 1, !dbg !670
  %4 = getelementptr inbounds nuw %"record.std.core:String", ptr %0, i32 0, i32 1, !dbg !670
  store i32 %3, ptr %4, align 8, !dbg !670
  %5 = getelementptr inbounds nuw %"record.std.core:String", ptr %0, i32 0, i32 2, !dbg !670
  store i32 42, ptr %5, align 4, !dbg !670
  %class.alloc = call noalias ptr addrspace(1) @llvm.cj.malloc.object(ptr @"std.core:IllegalArgumentException.ti", i32 56), !dbg !670
  %call = call ptr addrspace(1) @"_CNat24IllegalArgumentException6<init>HRNat6StringE"(ptr addrspace(1) %class.alloc, ptr %0, ptr @"std.core:IllegalArgumentException.ti"), !dbg !670
  call void @llvm.cj.throw.exception(ptr addrspace(1) %call) #35, !dbg !670
  unreachable, !dbg !670
}

define internal noundef i1 @"_CNat5RangeIlE7isEmptyHv$withoutTI"(ptr noalias readonly captures(none) %this, ptr %outerTI) #25 gc "cangjie" personality ptr @"__cj_personality_v0$" !dbg !671 !cj.param.layouts !588 {
allocas:
  %alloca = alloca i1, align 1
  br label %bb0

bb0:                                              ; preds = %allocas
  br label %bb1, !dbg !672

bb1:                                              ; preds = %bb0
  %field = getelementptr inbounds nuw %"record.std.core:Range<Int64>", ptr %this, i32 0, i32 5, !dbg !673
  %0 = load i1, ptr %field, align 1, !dbg !673
  br i1 %0, label %bb3, label %bb8, !dbg !674

bb3:                                              ; preds = %bb1
  %field1 = getelementptr inbounds nuw %"record.std.core:Range<Int64>", ptr %this, i32 0, i32 2, !dbg !675
  %1 = load i64, ptr %field1, align 1, !dbg !675
  %GT = icmp sgt i64 %1, 0, !dbg !675
  br i1 %GT, label %bb5, label %bb4, !dbg !676

bb5:                                              ; preds = %bb3
  %field2 = getelementptr inbounds nuw %"record.std.core:Range<Int64>", ptr %this, i32 0, i32 0, !dbg !677
  %2 = load i64, ptr %field2, align 1, !dbg !677
  %field3 = getelementptr inbounds nuw %"record.std.core:Range<Int64>", ptr %this, i32 0, i32 1, !dbg !678
  %3 = load i64, ptr %field3, align 1, !dbg !678
  %GT4 = icmp sgt i64 %2, %3, !dbg !677
  store i1 %GT4, ptr %alloca, align 1
  %4 = load i1, ptr %alloca, align 1, !dbg !672
  ret i1 %4, !dbg !672

bb4:                                              ; preds = %bb3
  %field5 = getelementptr inbounds nuw %"record.std.core:Range<Int64>", ptr %this, i32 0, i32 0, !dbg !679
  %5 = load i64, ptr %field5, align 1, !dbg !679
  %field6 = getelementptr inbounds nuw %"record.std.core:Range<Int64>", ptr %this, i32 0, i32 1, !dbg !680
  %6 = load i64, ptr %field6, align 1, !dbg !680
  %LT = icmp slt i64 %5, %6, !dbg !679
  store i1 %LT, ptr %alloca, align 1
  %7 = load i1, ptr %alloca, align 1, !dbg !672
  ret i1 %7, !dbg !672

bb8:                                              ; preds = %bb1
  %field7 = getelementptr inbounds nuw %"record.std.core:Range<Int64>", ptr %this, i32 0, i32 2, !dbg !681
  %8 = load i64, ptr %field7, align 1, !dbg !681
  %GT8 = icmp sgt i64 %8, 0, !dbg !681
  br i1 %GT8, label %bb10, label %bb9, !dbg !682

bb10:                                             ; preds = %bb8
  %field9 = getelementptr inbounds nuw %"record.std.core:Range<Int64>", ptr %this, i32 0, i32 0, !dbg !683
  %9 = load i64, ptr %field9, align 1, !dbg !683
  %field10 = getelementptr inbounds nuw %"record.std.core:Range<Int64>", ptr %this, i32 0, i32 1, !dbg !684
  %10 = load i64, ptr %field10, align 1, !dbg !684
  %GE = icmp sge i64 %9, %10, !dbg !683
  store i1 %GE, ptr %alloca, align 1
  %11 = load i1, ptr %alloca, align 1, !dbg !672
  ret i1 %11, !dbg !672

bb9:                                              ; preds = %bb8
  %field11 = getelementptr inbounds nuw %"record.std.core:Range<Int64>", ptr %this, i32 0, i32 0, !dbg !685
  %12 = load i64, ptr %field11, align 1, !dbg !685
  %field12 = getelementptr inbounds nuw %"record.std.core:Range<Int64>", ptr %this, i32 0, i32 1, !dbg !686
  %13 = load i64, ptr %field12, align 1, !dbg !686
  %LE = icmp sle i64 %12, %13, !dbg !685
  store i1 %LE, ptr %alloca, align 1
  %14 = load i1, ptr %alloca, align 1, !dbg !672
  ret i1 %14, !dbg !672
}

define internal noundef i1 @_CNat5RangeIlE7isEmptyHv(ptr addrspace(1) noalias readonly captures(none) %this, ptr %outerTI) #26 gc "cangjie" personality ptr @"__cj_personality_v0$" {
allocas:
  %alloca = alloca i1, align 1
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
  store i1 %GT4, ptr %alloca, align 1
  %4 = load i1, ptr %alloca, align 1
  ret i1 %4

bb4:                                              ; preds = %bb3
  %field5 = getelementptr inbounds nuw %"record.std.core:Range<Int64>", ptr addrspace(1) %this, i32 0, i32 0
  %5 = load i64, ptr addrspace(1) %field5, align 1
  %field6 = getelementptr inbounds nuw %"record.std.core:Range<Int64>", ptr addrspace(1) %this, i32 0, i32 1
  %6 = load i64, ptr addrspace(1) %field6, align 1
  %LT = icmp slt i64 %5, %6
  store i1 %LT, ptr %alloca, align 1
  %7 = load i1, ptr %alloca, align 1
  ret i1 %7

bb8:                                              ; preds = %bb1
  %field7 = getelementptr inbounds nuw %"record.std.core:Range<Int64>", ptr addrspace(1) %this, i32 0, i32 2
  %8 = load i64, ptr addrspace(1) %field7, align 1
  %GT8 = icmp sgt i64 %8, 0
  br i1 %GT8, label %bb10, label %bb9

bb10:                                             ; preds = %bb8
  %field9 = getelementptr inbounds nuw %"record.std.core:Range<Int64>", ptr addrspace(1) %this, i32 0, i32 0
  %9 = load i64, ptr addrspace(1) %field9, align 1
  %field10 = getelementptr inbounds nuw %"record.std.core:Range<Int64>", ptr addrspace(1) %this, i32 0, i32 1
  %10 = load i64, ptr addrspace(1) %field10, align 1
  %GE = icmp sge i64 %9, %10
  store i1 %GE, ptr %alloca, align 1
  %11 = load i1, ptr %alloca, align 1
  ret i1 %11

bb9:                                              ; preds = %bb8
  %field11 = getelementptr inbounds nuw %"record.std.core:Range<Int64>", ptr addrspace(1) %this, i32 0, i32 0
  %12 = load i64, ptr addrspace(1) %field11, align 1
  %field12 = getelementptr inbounds nuw %"record.std.core:Range<Int64>", ptr addrspace(1) %this, i32 0, i32 1
  %13 = load i64, ptr addrspace(1) %field12, align 1
  %LE = icmp sle i64 %12, %13
  store i1 %LE, ptr %alloca, align 1
  %14 = load i1, ptr %alloca, align 1
  ret i1 %14
}

define internal align 8 ptr addrspace(1) @"_CNat8IteratorICNat17StackTraceElementEE6<init>Hv"(ptr addrspace(1) noalias nonnull align 8 dereferenceable(8) %this, ptr %outerTI) #12 gc "cangjie" personality ptr @"__cj_personality_v0$" !dbg !687 {
allocas:
  %alloca = alloca ptr addrspace(1), align 8
  store ptr addrspace(1) null, ptr %alloca, align 8
  br label %bb0

bb0:                                              ; preds = %allocas
  store ptr addrspace(1) null, ptr %alloca, align 8, !dbg !689
  store ptr addrspace(1) %this, ptr %alloca, align 8
  br label %bb01, !dbg !690

bb01:                                             ; preds = %bb0
  br label %bb1, !dbg !690

bb1:                                              ; preds = %bb01
  %ti = load ptr, ptr addrspace(1) %this, align 8, !dbg !690, !invariant.load !7
  %finalizer.flags.addr = getelementptr inbounds nuw %TypeInfo, ptr %ti, i32 0, i32 2, !dbg !690
  %finalizer.flags = load i8, ptr %finalizer.flags.addr, align 1, !dbg !690
  %0 = and i8 %finalizer.flags, 2, !dbg !690
  %finalizer.required = icmp ne i8 %0, 0, !dbg !690
  br i1 %finalizer.required, label %finalizer.register, label %finalizer.return, !dbg !690

finalizer.return:                                 ; preds = %finalizer.register, %bb1
  %finalizer.receiver = phi ptr addrspace(1) [ %this, %bb1 ], [ %2, %finalizer.register ], !dbg !690
  store ptr addrspace(1) %finalizer.receiver, ptr %alloca, align 8
  %1 = load ptr addrspace(1), ptr %alloca, align 8, !dbg !689
  ret ptr addrspace(1) %1, !dbg !689

finalizer.register:                               ; preds = %bb1
  %2 = call ptr addrspace(1) @CJ_MCC_OnFinalizerCreated(ptr addrspace(1) %this), !dbg !690
  br label %finalizer.return, !dbg !690
}

declare ptr addrspace(1) @CJ_MCC_OnFinalizerCreated(ptr addrspace(1)) #27

define internal align 8 ptr addrspace(1) @"_CNat8IteratorIhE6<init>Hv"(ptr addrspace(1) noalias nonnull align 8 dereferenceable(8) %this, ptr %outerTI) #12 gc "cangjie" personality ptr @"__cj_personality_v0$" !dbg !691 {
allocas:
  %alloca = alloca ptr addrspace(1), align 8
  store ptr addrspace(1) null, ptr %alloca, align 8
  br label %bb0

bb0:                                              ; preds = %allocas
  store ptr addrspace(1) null, ptr %alloca, align 8, !dbg !692
  store ptr addrspace(1) %this, ptr %alloca, align 8
  br label %bb01, !dbg !693

bb01:                                             ; preds = %bb0
  br label %bb1, !dbg !693

bb1:                                              ; preds = %bb01
  %ti = load ptr, ptr addrspace(1) %this, align 8, !dbg !693, !invariant.load !7
  %finalizer.flags.addr = getelementptr inbounds nuw %TypeInfo, ptr %ti, i32 0, i32 2, !dbg !693
  %finalizer.flags = load i8, ptr %finalizer.flags.addr, align 1, !dbg !693
  %0 = and i8 %finalizer.flags, 2, !dbg !693
  %finalizer.required = icmp ne i8 %0, 0, !dbg !693
  br i1 %finalizer.required, label %finalizer.register, label %finalizer.return, !dbg !693

finalizer.return:                                 ; preds = %finalizer.register, %bb1
  %finalizer.receiver = phi ptr addrspace(1) [ %this, %bb1 ], [ %2, %finalizer.register ], !dbg !693
  store ptr addrspace(1) %finalizer.receiver, ptr %alloca, align 8
  %1 = load ptr addrspace(1), ptr %alloca, align 8, !dbg !692
  ret ptr addrspace(1) %1, !dbg !692

finalizer.register:                               ; preds = %bb1
  %2 = call ptr addrspace(1) @CJ_MCC_OnFinalizerCreated(ptr addrspace(1) %this), !dbg !693
  br label %finalizer.return, !dbg !693
}

define internal align 8 ptr addrspace(1) @"_CNat8IteratorIlE6<init>Hv"(ptr addrspace(1) noalias nonnull align 8 dereferenceable(8) %this, ptr %outerTI) #12 gc "cangjie" personality ptr @"__cj_personality_v0$" !dbg !694 {
allocas:
  %alloca = alloca ptr addrspace(1), align 8
  store ptr addrspace(1) null, ptr %alloca, align 8
  br label %bb0

bb0:                                              ; preds = %allocas
  store ptr addrspace(1) null, ptr %alloca, align 8, !dbg !695
  store ptr addrspace(1) %this, ptr %alloca, align 8
  br label %bb01, !dbg !696

bb01:                                             ; preds = %bb0
  br label %bb1, !dbg !696

bb1:                                              ; preds = %bb01
  %ti = load ptr, ptr addrspace(1) %this, align 8, !dbg !696, !invariant.load !7
  %finalizer.flags.addr = getelementptr inbounds nuw %TypeInfo, ptr %ti, i32 0, i32 2, !dbg !696
  %finalizer.flags = load i8, ptr %finalizer.flags.addr, align 1, !dbg !696
  %0 = and i8 %finalizer.flags, 2, !dbg !696
  %finalizer.required = icmp ne i8 %0, 0, !dbg !696
  br i1 %finalizer.required, label %finalizer.register, label %finalizer.return, !dbg !696

finalizer.return:                                 ; preds = %finalizer.register, %bb1
  %finalizer.receiver = phi ptr addrspace(1) [ %this, %bb1 ], [ %2, %finalizer.register ], !dbg !696
  store ptr addrspace(1) %finalizer.receiver, ptr %alloca, align 8
  %1 = load ptr addrspace(1), ptr %alloca, align 8, !dbg !695
  ret ptr addrspace(1) %1, !dbg !695

finalizer.register:                               ; preds = %bb1
  %2 = call ptr addrspace(1) @CJ_MCC_OnFinalizerCreated(ptr addrspace(1) %this), !dbg !696
  br label %finalizer.return, !dbg !696
}

define internal noundef i64 @_CNatXRNat5ArrayIlE4sizepgHv(ptr noalias readonly captures(none) dereferenceable(24) %this, ptr %outerTI) #12 gc "cangjie" personality ptr @"__cj_personality_v0$" !dbg !697 !cj.param.layouts !572 {
allocas:
  %alloca = alloca i64, align 8
  br label %bb0

bb0:                                              ; preds = %allocas
  %field = getelementptr inbounds nuw %"record.std.core:Array<T>", ptr %this, i32 0, i32 2, !dbg !698
  %0 = load i64, ptr %field, align 1, !dbg !698, !range !447
  store i64 %0, ptr %alloca, align 8
  %1 = load i64, ptr %alloca, align 8, !dbg !699
  ret i64 %1, !dbg !699
}

declare !cj.param.layouts !472 nonnull align 8 dereferenceable(64) ptr addrspace(1) @"_CNat9Exception6<init>HRNat6StringE"(ptr addrspace(1) nonnull align 8 dereferenceable(64), ptr readonly captures(none), ptr) #12 gc "cangjie"

declare nonnull align 8 dereferenceable(40) ptr addrspace(1) @"_CNat13StringBuilder6<init>Hl"(ptr addrspace(1) nonnull align 8 dereferenceable(40), i64 noundef, ptr) #12 gc "cangjie"

declare !cj.param.layouts !700 void @_CNat13StringBuilder6appendHRNat6StringE(ptr noalias writable sret(%Unit.Type), ptr addrspace(1) nonnull align 8 dereferenceable(40), ptr readonly captures(none), ptr) #12 gc "cangjie"

declare void @_CNat13StringBuilder6appendHl(ptr noalias writable sret(%Unit.Type), ptr addrspace(1) nonnull align 8 dereferenceable(40), i64 noundef, ptr) #12 gc "cangjie"

declare void @_CNat13StringBuilder8toStringHv(ptr noalias writable sret(%"record.std.core:String"), ptr addrspace(1), ptr) #12 gc "cangjie"

declare void @"_CNatUarray$13rangeToStringHllllbbb"(ptr noalias writable sret(%"record.std.core:String"), i64 noundef, i64 noundef, i64 noundef, i64 noundef, i1 noundef, i1 noundef, i1 noundef) #12 gc "cangjie"

; Function Attrs: noinline
define ptr @_CGP2tvir2Hv(ptr %param) #28 gc "cangjie" personality ptr @"__cj_personality_v0$" {
allocas:
  %macro.reset.original.exception = alloca ptr addrspace(1), align 8
  store ptr addrspace(1) null, ptr %macro.reset.original.exception, align 8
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
  store ptr addrspace(1) %post.throw, ptr %macro.reset.original.exception, align 8
  %10 = getelementptr inbounds nuw %struct.macro.reset.v2, ptr %param, i32 0, i32 0
  %11 = load ptr, ptr %10, align 1
  %12 = getelementptr inbounds nuw %struct.macro.reset.v2, ptr %param, i32 0, i32 1
  %13 = load ptr, ptr %12, align 1
  %14 = load ptr addrspace(1), ptr %macro.reset.original.exception, align 8
  %15 = call ptr asm sideeffect "", "=r,0"(ptr addrspace(1) %14) #36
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
  call void @llvm.cj.throw.exception(ptr addrspace(1) %26) #35
  unreachable

reset.export.status.2:                            ; preds = %reset.error.not.reported
  %27 = getelementptr inbounds nuw %struct.macro.reset.v2, ptr %param, i32 0, i32 0
  %28 = load ptr, ptr %27, align 1
  %29 = getelementptr inbounds nuw %struct.macro.reset.v2, ptr %param, i32 0, i32 1
  %30 = load ptr, ptr %29, align 1
  %31 = call i32 @wrapper.reset.notify.v2(ptr %28, ptr %30, i32 4, ptr null, i64 0, ptr @.macro.reset.v2.failure.1, i64 60)
  %32 = load ptr addrspace(1), ptr %macro.reset.original.exception, align 8
  call void @llvm.cj.throw.exception(ptr addrspace(1) %32) #35
  unreachable

reset.export.status.3:                            ; preds = %reset.error.not.reported
  %33 = getelementptr inbounds nuw %struct.macro.reset.v2, ptr %param, i32 0, i32 0
  %34 = load ptr, ptr %33, align 1
  %35 = getelementptr inbounds nuw %struct.macro.reset.v2, ptr %param, i32 0, i32 1
  %36 = load ptr, ptr %35, align 1
  %37 = call i32 @wrapper.reset.notify.v2(ptr %34, ptr %36, i32 4, ptr null, i64 0, ptr @.macro.reset.v2.failure.2, i64 60)
  %38 = load ptr addrspace(1), ptr %macro.reset.original.exception, align 8
  call void @llvm.cj.throw.exception(ptr addrspace(1) %38) #35
  unreachable

reset.export.status.4:                            ; preds = %reset.error.not.reported
  %39 = getelementptr inbounds nuw %struct.macro.reset.v2, ptr %param, i32 0, i32 0
  %40 = load ptr, ptr %39, align 1
  %41 = getelementptr inbounds nuw %struct.macro.reset.v2, ptr %param, i32 0, i32 1
  %42 = load ptr, ptr %41, align 1
  %43 = call i32 @wrapper.reset.notify.v2(ptr %40, ptr %42, i32 3, ptr null, i64 0, ptr @.macro.reset.v2.failure.3, i64 60)
  %44 = load ptr addrspace(1), ptr %macro.reset.original.exception, align 8
  call void @llvm.cj.throw.exception(ptr addrspace(1) %44) #35
  unreachable

reset.export.status.5:                            ; preds = %reset.error.not.reported
  %45 = getelementptr inbounds nuw %struct.macro.reset.v2, ptr %param, i32 0, i32 0
  %46 = load ptr, ptr %45, align 1
  %47 = getelementptr inbounds nuw %struct.macro.reset.v2, ptr %param, i32 0, i32 1
  %48 = load ptr, ptr %47, align 1
  %49 = call i32 @wrapper.reset.notify.v2(ptr %46, ptr %48, i32 4, ptr null, i64 0, ptr @.macro.reset.v2.failure.4, i64 60)
  %50 = load ptr addrspace(1), ptr %macro.reset.original.exception, align 8
  call void @llvm.cj.throw.exception(ptr addrspace(1) %50) #35
  unreachable

reset.export.unknown.status:                      ; preds = %reset.error.not.reported
  %51 = getelementptr inbounds nuw %struct.macro.reset.v2, ptr %param, i32 0, i32 0
  %52 = load ptr, ptr %51, align 1
  %53 = getelementptr inbounds nuw %struct.macro.reset.v2, ptr %param, i32 0, i32 1
  %54 = load ptr, ptr %53, align 1
  %55 = call i32 @wrapper.reset.notify.v2(ptr %52, ptr %54, i32 4, ptr null, i64 0, ptr @.macro.reset.v2.failure.5, i64 98)
  %56 = load ptr addrspace(1), ptr %macro.reset.original.exception, align 8
  call void @llvm.cj.throw.exception(ptr addrspace(1) %56) #35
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
  call void @llvm.cj.throw.exception(ptr addrspace(1) %62) #35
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
attributes #21 = { nounwind memory(argmem: readwrite) "gc-leaf-function" }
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
!240 = !DILocation(line: 51, column: 69, scope: !241)
!241 = distinct !DILexicalBlock(scope: !238, file: !207, line: 51, column: 69)
!242 = !DILocation(line: 0, scope: !241, isImplicitCode: true)
!243 = !DILocation(line: 51, column: 27, scope: !244)
!244 = distinct !DILexicalBlock(scope: !238, file: !207, line: 51, column: 27)
!245 = !DILocation(line: 0, scope: !244, isImplicitCode: true)
!246 = !DILocation(line: 51, column: 41, scope: !247)
!247 = distinct !DILexicalBlock(scope: !238, file: !207, line: 51, column: 41)
!248 = !DILocation(line: 0, scope: !247, isImplicitCode: true)
!249 = !DILocation(line: 51, column: 55, scope: !250)
!250 = distinct !DILexicalBlock(scope: !238, file: !207, line: 51, column: 55)
!251 = !DILocation(line: 0, scope: !250, isImplicitCode: true)
!252 = distinct !DISubprogram(scope: !195, file: !207, line: 73, type: !196, scopeLine: 73, flags: DIFlagPrototyped, spFlags: DISPFlagDefinition, unit: !90)
!253 = !{i32 0, %"Tuple<Int64,Int64>" undef}
!254 = !DILocation(line: 73, column: 46, scope: !252)
!255 = !DILocation(line: 73, column: 53, scope: !252)
!256 = distinct !DISubprogram(scope: !195, file: !207, line: 47, type: !196, scopeLine: 47, flags: DIFlagPrototyped, spFlags: DISPFlagDefinition, unit: !90)
!257 = !DILocation(line: 48, column: 9, scope: !256)
!258 = !DILocation(line: 48, column: 5, scope: !256)
!259 = !DILocation(line: 48, column: 23, scope: !256)
!260 = !DILocation(line: 48, column: 19, scope: !256)
!261 = !DILocation(line: 0, scope: !256, isImplicitCode: true)
!262 = !DILocation(line: 48, column: 61, scope: !256)
!263 = !DILocation(line: 48, column: 57, scope: !256)
!264 = distinct !DISubprogram(scope: !195, file: !207, line: 17, type: !196, scopeLine: 17, flags: DIFlagPrototyped, spFlags: DISPFlagDefinition, unit: !90)
!265 = !DILocation(line: 17, column: 36, scope: !264)
!266 = distinct !DISubprogram(scope: !195, file: !207, line: 27, type: !196, scopeLine: 27, flags: DIFlagPrototyped, spFlags: DISPFlagDefinition, unit: !90)
!267 = !DILocation(line: 27, column: 45, scope: !266)
!268 = distinct !DISubprogram(scope: !195, file: !207, line: 44, type: !196, scopeLine: 44, flags: DIFlagPrototyped, spFlags: DISPFlagDefinition, unit: !90)
!269 = !DILocation(line: 45, column: 9, scope: !268)
!270 = !DILocation(line: 45, column: 5, scope: !268)
!271 = !DILocation(line: 0, scope: !268, isImplicitCode: true)
!272 = !DILocation(line: 45, column: 33, scope: !268)
!273 = !DILocation(line: 45, column: 29, scope: !268)
!274 = distinct !DISubprogram(scope: !195, file: !207, line: 56, type: !196, scopeLine: 56, flags: DIFlagPrototyped, spFlags: DISPFlagDefinition, unit: !90)
!275 = !DILocation(line: 57, column: 5, scope: !274)
!276 = !DILocation(line: 0, scope: !274, isImplicitCode: true)
!277 = !DILocation(line: 57, column: 29, scope: !278)
!278 = distinct !DILexicalBlock(scope: !274, file: !207, line: 57, column: 29)
!279 = !DILocation(line: 0, scope: !278, isImplicitCode: true)
!280 = !DILocation(line: 57, column: 47, scope: !281)
!281 = distinct !DILexicalBlock(scope: !274, file: !207, line: 57, column: 47)
!282 = !DILocation(line: 0, scope: !281, isImplicitCode: true)
!283 = !DILocation(line: 57, column: 64, scope: !284)
!284 = distinct !DILexicalBlock(scope: !274, file: !207, line: 57, column: 64)
!285 = !DILocation(line: 0, scope: !284, isImplicitCode: true)
!286 = !DILocation(line: 57, column: 81, scope: !287)
!287 = distinct !DILexicalBlock(scope: !274, file: !207, line: 57, column: 81)
!288 = !DILocation(line: 0, scope: !287, isImplicitCode: true)
!289 = distinct !DISubprogram(scope: !195, file: !207, line: 38, type: !196, scopeLine: 38, flags: DIFlagPrototyped, spFlags: DISPFlagDefinition, unit: !90)
!290 = !DILocation(line: 38, column: 49, scope: !289)
!291 = !DILocation(line: 38, column: 59, scope: !289)
!292 = !DILocation(line: 38, column: 48, scope: !289)
!293 = distinct !DISubprogram(scope: !195, file: !207, line: 66, type: !196, scopeLine: 66, flags: DIFlagPrototyped, spFlags: DISPFlagDefinition, unit: !90)
!294 = !DILocation(line: 66, column: 37, scope: !293)
!295 = distinct !DISubprogram(scope: !195, file: !207, line: 65, type: !196, scopeLine: 65, flags: DIFlagPrototyped, spFlags: DISPFlagDefinition, unit: !90)
!296 = !DILocation(line: 65, column: 36, scope: !295)
!297 = distinct !DISubprogram(scope: !195, file: !207, line: 42, type: !196, scopeLine: 42, flags: DIFlagPrototyped, spFlags: DISPFlagDefinition, unit: !90)
!298 = !DILocation(line: 42, column: 50, scope: !297)
!299 = distinct !DISubprogram(scope: !195, file: !207, line: 26, type: !196, scopeLine: 26, flags: DIFlagPrototyped, spFlags: DISPFlagDefinition, unit: !90)
!300 = !DILocation(line: 26, column: 49, scope: !299)
!301 = distinct !DISubprogram(scope: !195, file: !207, line: 39, type: !196, scopeLine: 39, flags: DIFlagPrototyped, spFlags: DISPFlagDefinition, unit: !90)
!302 = !DILocation(line: 39, column: 47, scope: !301)
!303 = distinct !DISubprogram(scope: !195, file: !207, line: 59, type: !196, scopeLine: 59, flags: DIFlagPrototyped, spFlags: DISPFlagDefinition, unit: !90)
!304 = !DILocation(line: 0, scope: !303, isImplicitCode: true)
!305 = !{i32 0, i32 3}
!306 = !DILocation(line: 60, column: 5, scope: !307)
!307 = distinct !DILexicalBlock(scope: !303, file: !207, line: 60, column: 5)
!308 = !DILocation(line: 0, scope: !307, isImplicitCode: true)
!309 = !DILocation(line: 60, column: 30, scope: !310)
!310 = distinct !DILexicalBlock(scope: !303, file: !207, line: 60, column: 30)
!311 = !DILocation(line: 0, scope: !310, isImplicitCode: true)
!312 = !DILocation(line: 60, column: 5, scope: !303)
!313 = !DILocation(line: 60, column: 52, scope: !314)
!314 = distinct !DILexicalBlock(scope: !303, file: !207, line: 60, column: 52)
!315 = !DILocation(line: 0, scope: !314, isImplicitCode: true)
!316 = !DILocation(line: 60, column: 72, scope: !317)
!317 = distinct !DILexicalBlock(scope: !303, file: !207, line: 60, column: 72)
!318 = !DILocation(line: 0, scope: !317, isImplicitCode: true)
!319 = distinct !DISubprogram(scope: !195, file: !207, line: 35, type: !196, scopeLine: 35, flags: DIFlagPrototyped, spFlags: DISPFlagDefinition, unit: !90)
!320 = !DILocation(line: 35, column: 52, scope: !319)
!321 = distinct !DISubprogram(scope: !195, file: !207, line: 29, type: !196, scopeLine: 29, flags: DIFlagPrototyped, spFlags: DISPFlagDefinition, unit: !90)
!322 = !DILocation(line: 29, column: 48, scope: !321)
!323 = distinct !DISubprogram(scope: !195, file: !207, line: 43, type: !196, scopeLine: 43, flags: DIFlagPrototyped, spFlags: DISPFlagDefinition, unit: !90)
!324 = !DILocation(line: 43, column: 53, scope: !323)
!325 = !DILocation(line: 43, column: 49, scope: !323)
!326 = !DILocation(line: 43, column: 62, scope: !323)
!327 = !DILocation(line: 0, scope: !323, isImplicitCode: true)
!328 = !DILocation(line: 43, column: 77, scope: !323)
!329 = distinct !DISubprogram(scope: !195, file: !207, line: 69, type: !196, scopeLine: 69, flags: DIFlagPrototyped, spFlags: DISPFlagDefinition, unit: !90)
!330 = !DILocation(line: 69, column: 38, scope: !329)
!331 = distinct !DISubprogram(scope: !195, file: !207, line: 30, type: !196, scopeLine: 30, flags: DIFlagPrototyped, spFlags: DISPFlagDefinition, unit: !90)
!332 = !DILocation(line: 30, column: 50, scope: !331)
!333 = distinct !DISubprogram(scope: !195, file: !207, line: 22, type: !196, scopeLine: 22, flags: DIFlagPrototyped, spFlags: DISPFlagDefinition, unit: !90)
!334 = !DILocation(line: 22, column: 39, scope: !333)
!335 = distinct !DISubprogram(scope: !195, file: !207, line: 72, type: !196, scopeLine: 72, flags: DIFlagPrototyped, spFlags: DISPFlagDefinition, unit: !90)
!336 = !{i32 0, %"Tuple<Int8,Tuple<Int16,Int32>,Int64>" undef}
!337 = !DILocation(line: 72, column: 63, scope: !335)
!338 = distinct !DISubprogram(scope: !195, file: !207, line: 74, type: !196, scopeLine: 74, flags: DIFlagPrototyped, spFlags: DISPFlagDefinition, unit: !90)
!339 = !{i32 0, %"enum.std.core:Option<Int64>" undef}
!340 = !DILocation(line: 0, scope: !338, isImplicitCode: true)
!341 = !DILocation(line: 75, column: 5, scope: !342)
!342 = distinct !DILexicalBlock(scope: !338, file: !207, line: 75, column: 5)
!343 = !DILocation(line: 0, scope: !342, isImplicitCode: true)
!344 = !DILocation(line: 75, column: 33, scope: !345)
!345 = distinct !DILexicalBlock(scope: !338, file: !207, line: 75, column: 33)
!346 = !DILocation(line: 0, scope: !345, isImplicitCode: true)
!347 = !DILocation(line: 75, column: 5, scope: !338)
!348 = !DILocation(line: 75, column: 49, scope: !349)
!349 = distinct !DILexicalBlock(scope: !338, file: !207, line: 75, column: 49)
!350 = !DILocation(line: 0, scope: !349, isImplicitCode: true)
!351 = distinct !DISubprogram(scope: !195, file: !207, line: 80, type: !196, scopeLine: 80, flags: DIFlagPrototyped, spFlags: DISPFlagDefinition, unit: !90)
!352 = !DILocation(line: 0, scope: !351, isImplicitCode: true)
!353 = !DILocation(line: 81, column: 5, scope: !354)
!354 = distinct !DILexicalBlock(scope: !351, file: !207, line: 81, column: 5)
!355 = !DILocation(line: 0, scope: !354, isImplicitCode: true)
!356 = !DILocation(line: 81, column: 33, scope: !357)
!357 = distinct !DILexicalBlock(scope: !351, file: !207, line: 81, column: 33)
!358 = !DILocation(line: 0, scope: !357, isImplicitCode: true)
!359 = !DILocation(line: 81, column: 5, scope: !351)
!360 = !DILocation(line: 81, column: 50, scope: !361)
!361 = distinct !DILexicalBlock(scope: !351, file: !207, line: 81, column: 50)
!362 = !DILocation(line: 0, scope: !361, isImplicitCode: true)
!363 = distinct !DISubprogram(scope: !195, file: !207, line: 40, type: !196, scopeLine: 40, flags: DIFlagPrototyped, spFlags: DISPFlagDefinition, unit: !90)
!364 = !DILocation(line: 40, column: 51, scope: !363)
!365 = distinct !DISubprogram(scope: !195, file: !207, line: 53, type: !196, scopeLine: 53, flags: DIFlagPrototyped, spFlags: DISPFlagDefinition, unit: !90)
!366 = !DILocation(line: 53, column: 20, scope: !365)
!367 = !DILocation(line: 54, column: 5, scope: !365)
!368 = !DILocation(line: 54, column: 105, scope: !369)
!369 = distinct !DILexicalBlock(scope: !365, file: !207, line: 54, column: 105)
!370 = !DILocation(line: 0, scope: !369, isImplicitCode: true)
!371 = !DILocation(line: 54, column: 43, scope: !372)
!372 = distinct !DILexicalBlock(scope: !365, file: !207, line: 54, column: 45)
!373 = !DILocation(line: 0, scope: !372, isImplicitCode: true)
!374 = !DILocation(line: 54, column: 58, scope: !375)
!375 = distinct !DILexicalBlock(scope: !365, file: !207, line: 54, column: 60)
!376 = !DILocation(line: 0, scope: !375, isImplicitCode: true)
!377 = !DILocation(line: 54, column: 74, scope: !378)
!378 = distinct !DILexicalBlock(scope: !365, file: !207, line: 54, column: 76)
!379 = !DILocation(line: 0, scope: !378, isImplicitCode: true)
!380 = !DILocation(line: 54, column: 90, scope: !381)
!381 = distinct !DILexicalBlock(scope: !365, file: !207, line: 54, column: 92)
!382 = !DILocation(line: 0, scope: !381, isImplicitCode: true)
!383 = !DILocation(line: 54, column: 28, scope: !384)
!384 = distinct !DILexicalBlock(scope: !365, file: !207, line: 54, column: 30)
!385 = !DILocation(line: 0, scope: !384, isImplicitCode: true)
!386 = distinct !DISubprogram(scope: !195, file: !207, line: 18, type: !196, scopeLine: 18, flags: DIFlagPrototyped, spFlags: DISPFlagDefinition, unit: !90)
!387 = !DILocation(line: 18, column: 41, scope: !386)
!388 = distinct !DISubprogram(scope: !195, file: !207, line: 32, type: !196, scopeLine: 32, flags: DIFlagPrototyped, spFlags: DISPFlagDefinition, unit: !90)
!389 = !DILocation(line: 32, column: 47, scope: !388)
!390 = distinct !DISubprogram(scope: !195, file: !207, line: 28, type: !196, scopeLine: 28, flags: DIFlagPrototyped, spFlags: DISPFlagDefinition, unit: !90)
!391 = !DILocation(line: 28, column: 51, scope: !390)
!392 = distinct !DISubprogram(scope: !195, file: !207, line: 23, type: !196, scopeLine: 23, flags: DIFlagPrototyped, spFlags: DISPFlagDefinition, unit: !90)
!393 = !DILocation(line: 23, column: 41, scope: !392)
!394 = distinct !DISubprogram(scope: !195, file: !207, line: 77, type: !196, scopeLine: 77, flags: DIFlagPrototyped, spFlags: DISPFlagDefinition, unit: !90)
!395 = !{i32 0, %"enum.std.core:Option<Int32>" undef}
!396 = !DILocation(line: 0, scope: !394, isImplicitCode: true)
!397 = !DILocation(line: 78, column: 5, scope: !398)
!398 = distinct !DILexicalBlock(scope: !394, file: !207, line: 78, column: 5)
!399 = !DILocation(line: 0, scope: !398, isImplicitCode: true)
!400 = !DILocation(line: 78, column: 33, scope: !401)
!401 = distinct !DILexicalBlock(scope: !394, file: !207, line: 78, column: 37)
!402 = !DILocation(line: 0, scope: !401, isImplicitCode: true)
!403 = !DILocation(line: 78, column: 5, scope: !394)
!404 = !DILocation(line: 78, column: 53, scope: !405)
!405 = distinct !DILexicalBlock(scope: !394, file: !207, line: 78, column: 53)
!406 = !DILocation(line: 0, scope: !405, isImplicitCode: true)
!407 = distinct !DISubprogram(scope: !195, file: !207, line: 34, type: !196, scopeLine: 34, flags: DIFlagPrototyped, spFlags: DISPFlagDefinition, unit: !90)
!408 = !DILocation(line: 34, column: 50, scope: !407)
!409 = distinct !DISubprogram(scope: !195, file: !207, line: 33, type: !196, scopeLine: 33, flags: DIFlagPrototyped, spFlags: DISPFlagDefinition, unit: !90)
!410 = !DILocation(line: 33, column: 53, scope: !409)
!411 = distinct !DISubprogram(scope: !195, file: !207, line: 36, type: !196, scopeLine: 36, flags: DIFlagPrototyped, spFlags: DISPFlagDefinition, unit: !90)
!412 = !DILocation(line: 36, column: 51, scope: !411)
!413 = distinct !DISubprogram(scope: !195, file: !207, line: 20, type: !196, scopeLine: 20, flags: DIFlagPrototyped, spFlags: DISPFlagDefinition, unit: !90)
!414 = !DILocation(line: 20, column: 42, scope: !413)
!415 = distinct !DISubprogram(scope: !195, file: !207, line: 31, type: !196, scopeLine: 31, flags: DIFlagPrototyped, spFlags: DISPFlagDefinition, unit: !90)
!416 = !DILocation(line: 31, column: 51, scope: !415)
!417 = distinct !DISubprogram(scope: !195, file: !207, line: 83, type: !196, scopeLine: 83, flags: DIFlagPrototyped, spFlags: DISPFlagDefinition, unit: !90)
!418 = !DILocation(line: 0, scope: !417, isImplicitCode: true)
!419 = !DILocation(line: 84, column: 5, scope: !420)
!420 = distinct !DILexicalBlock(scope: !417, file: !207, line: 84, column: 5)
!421 = !DILocation(line: 0, scope: !420, isImplicitCode: true)
!422 = !DILocation(line: 84, column: 30, scope: !423)
!423 = distinct !DILexicalBlock(scope: !417, file: !207, line: 84, column: 30)
!424 = !DILocation(line: 0, scope: !423, isImplicitCode: true)
!425 = !DILocation(line: 84, column: 5, scope: !417)
!426 = !DILocation(line: 84, column: 52, scope: !427)
!427 = distinct !DILexicalBlock(scope: !417, file: !207, line: 84, column: 52)
!428 = !DILocation(line: 0, scope: !427, isImplicitCode: true)
!429 = distinct !DISubprogram(scope: !195, file: !207, line: 37, type: !196, scopeLine: 37, flags: DIFlagPrototyped, spFlags: DISPFlagDefinition, unit: !90)
!430 = !DILocation(line: 37, column: 55, scope: !429)
!431 = distinct !DISubprogram(scope: !195, file: !207, line: 24, type: !196, scopeLine: 24, flags: DIFlagPrototyped, spFlags: DISPFlagDefinition, unit: !90)
!432 = !DILocation(line: 24, column: 48, scope: !431)
!433 = !DILocation(line: 24, column: 42, scope: !431)
!434 = distinct !DISubprogram(scope: !195, file: !207, line: 62, type: !196, scopeLine: 62, flags: DIFlagPrototyped, spFlags: DISPFlagDefinition, unit: !90)
!435 = !DILocation(line: 0, scope: !434, isImplicitCode: true)
!436 = !DILocation(line: 63, column: 30, scope: !434)
!437 = !DILocation(line: 63, column: 5, scope: !434)
!438 = !DILocation(line: 63, column: 51, scope: !434)
!439 = !DILocation(line: 63, column: 71, scope: !434)
!440 = distinct !DISubprogram(scope: !195, file: !441, line: 476, type: !196, scopeLine: 476, flags: DIFlagPrototyped, spFlags: DISPFlagDefinition, unit: !90)
!441 = !DIFile(filename: "array_common.cj", directory: "std.core")
!442 = !{i32 1, %"record.std.core:Array<T>" undef}
!443 = !DILocation(line: 0, scope: !440, isImplicitCode: true)
!444 = !DILocation(line: 476, column: 12, scope: !440)
!445 = !DILocation(line: 477, column: 9, scope: !440)
!446 = !DILocation(line: 478, column: 20, scope: !440)
!447 = !{i64 0, i64 -9223372036854775808}
!448 = !DILocation(line: 478, column: 9, scope: !440)
!449 = !DILocation(line: 479, column: 9, scope: !440)
!450 = distinct !DISubprogram(scope: !195, file: !441, line: 501, type: !196, scopeLine: 501, flags: DIFlagPrototyped, spFlags: DISPFlagDefinition, unit: !90)
!451 = !DILocation(line: 502, column: 13, scope: !450)
!452 = !DILocation(line: 502, column: 31, scope: !450)
!453 = !DILocation(line: 502, column: 9, scope: !450)
!454 = !DILocation(line: 503, column: 37, scope: !450)
!455 = !DILocation(line: 503, column: 49, scope: !450)
!456 = !DILocation(line: 503, column: 32, scope: !450)
!457 = !DILocation(line: 0, scope: !450, isImplicitCode: true)
!458 = !DILocation(line: 504, column: 13, scope: !450)
!459 = !DILocation(line: 507, column: 20, scope: !450)
!460 = distinct !DISubprogram(scope: !195, file: !461, line: 1758, type: !196, scopeLine: 1758, flags: DIFlagPrototyped, spFlags: DISPFlagDefinition, unit: !90)
!461 = !DIFile(filename: "array.cj", directory: "std.core")
!462 = !{!"AvailableExternallyLinkage"}
!463 = !DILocation(line: 1759, column: 5, scope: !460)
!464 = !DILocation(line: 1759, column: 6, scope: !460)
!465 = !DILocation(line: 1759, column: 37, scope: !460)
!466 = !DILocation(line: 1759, column: 45, scope: !460)
!467 = !DILocation(line: 1759, column: 67, scope: !460)
!468 = !DILocation(line: 1759, column: 79, scope: !460)
!469 = !DILocation(line: 0, scope: !460, isImplicitCode: true)
!470 = distinct !DISubprogram(scope: !195, file: !471, line: 15, type: !196, scopeLine: 15, flags: DIFlagPrototyped, spFlags: DISPFlagDefinition, unit: !90)
!471 = !DIFile(filename: "index_out_of_bounds_exception.cj", directory: "std.core")
!472 = !{i32 1, %"record.std.core:String" undef}
!473 = !DILocation(line: 0, scope: !470, isImplicitCode: true)
!474 = !DILocation(line: 16, column: 9, scope: !470)
!475 = distinct !DISubprogram(scope: !195, file: !441, line: 476, type: !196, scopeLine: 476, flags: DIFlagPrototyped, spFlags: DISPFlagDefinition, unit: !90)
!476 = !DILocation(line: 0, scope: !475, isImplicitCode: true)
!477 = !DILocation(line: 476, column: 12, scope: !475)
!478 = !DILocation(line: 477, column: 9, scope: !475)
!479 = !DILocation(line: 478, column: 20, scope: !475)
!480 = !DILocation(line: 478, column: 9, scope: !475)
!481 = !DILocation(line: 479, column: 9, scope: !475)
!482 = distinct !DISubprogram(scope: !195, file: !441, line: 476, type: !196, scopeLine: 476, flags: DIFlagPrototyped, spFlags: DISPFlagDefinition, unit: !90)
!483 = !DILocation(line: 0, scope: !482, isImplicitCode: true)
!484 = !DILocation(line: 476, column: 12, scope: !482)
!485 = !DILocation(line: 477, column: 9, scope: !482)
!486 = !DILocation(line: 478, column: 20, scope: !482)
!487 = !DILocation(line: 478, column: 9, scope: !482)
!488 = !DILocation(line: 479, column: 9, scope: !482)
!489 = distinct !DISubprogram(scope: !195, file: !490, line: 96, type: !196, scopeLine: 96, flags: DIFlagPrototyped, spFlags: DISPFlagDefinition, unit: !90)
!490 = !DIFile(filename: "range.cj", directory: "std.core")
!491 = !DILocation(line: 0, scope: !489, isImplicitCode: true)
!492 = !DILocation(line: 96, column: 5, scope: !489)
!493 = !DILocation(line: 97, column: 9, scope: !489)
!494 = !DILocation(line: 98, column: 9, scope: !489)
!495 = !DILocation(line: 100, column: 9, scope: !489)
!496 = !DILocation(line: 101, column: 24, scope: !489)
!497 = !DILocation(line: 101, column: 9, scope: !489)
!498 = distinct !DISubprogram(scope: !195, file: !499, line: 1645, type: !196, scopeLine: 1645, flags: DIFlagPrototyped, spFlags: DISPFlagDefinition, unit: !90)
!499 = !DIFile(filename: "comparable.cj", directory: "std.core")
!500 = !{i32 2, %"record.std.core:Array<T>" undef}
!501 = !DILocation(line: 1646, column: 19, scope: !498)
!502 = !DILocation(line: 1646, column: 15, scope: !498)
!503 = !DILocation(line: 0, scope: !498, isImplicitCode: true)
!504 = !DILocation(line: 1646, column: 5, scope: !498)
!505 = !DILocation(line: 1647, column: 9, scope: !498)
!506 = !DILocation(line: 1647, column: 5, scope: !498)
!507 = !DILocation(line: 1650, column: 18, scope: !498)
!508 = !DILocation(line: 1650, column: 5, scope: !509)
!509 = distinct !DILexicalBlock(scope: !510, file: !499, line: 1650, column: 5)
!510 = distinct !DILexicalBlock(scope: !498, file: !499, line: 1650, column: 5)
!511 = !DILocation(line: 0, scope: !509, isImplicitCode: true)
!512 = !DILocation(line: 1650, column: 5, scope: !513)
!513 = distinct !DILexicalBlock(scope: !509, file: !499, line: 1650, column: 5)
!514 = !DILocation(line: 0, scope: !513, isImplicitCode: true)
!515 = !DILocation(line: 1655, column: 12, scope: !498)
!516 = !DILocation(line: 1651, column: 13, scope: !517)
!517 = distinct !DILexicalBlock(scope: !518, file: !499, line: 1651, column: 13)
!518 = distinct !DILexicalBlock(scope: !509, file: !499, line: 1651, column: 13)
!519 = !DILocation(line: 1651, column: 9, scope: !517)
!520 = !DILocation(line: 1652, column: 13, scope: !517)
!521 = !DILocation(line: 0, scope: !517, isImplicitCode: true)
!522 = distinct !DISubprogram(scope: !195, file: !461, line: 98, type: !196, scopeLine: 98, flags: DIFlagPrototyped, spFlags: DISPFlagDefinition, unit: !90)
!523 = !DILocation(line: 0, scope: !522, isImplicitCode: true)
!524 = !DILocation(line: 99, column: 9, scope: !522)
!525 = !DILocation(line: 100, column: 23, scope: !522)
!526 = !DILocation(line: 100, column: 9, scope: !522)
!527 = !DILocation(line: 101, column: 9, scope: !522)
!528 = distinct !DISubprogram(scope: !195, file: !461, line: 605, type: !196, scopeLine: 605, flags: DIFlagPrototyped, spFlags: DISPFlagDefinition, unit: !90)
!529 = !{i32 1, %"record.std.core:Array<T>" undef, i32 2, %"record.std.core:Range<Int64>" undef}
!530 = !DILocation(line: 606, column: 13, scope: !528)
!531 = !DILocation(line: 606, column: 9, scope: !528)
!532 = !DILocation(line: 607, column: 13, scope: !528)
!533 = !DILocation(line: 610, column: 46, scope: !528)
!534 = !DILocation(line: 0, scope: !528, isImplicitCode: true)
!535 = !DILocation(line: 611, column: 14, scope: !528)
!536 = !DILocation(line: 611, column: 13, scope: !528)
!537 = !DILocation(line: 611, column: 9, scope: !528)
!538 = !DILocation(line: 612, column: 13, scope: !528)
!539 = !DILocation(line: 616, column: 25, scope: !528)
!540 = !DILocation(line: 616, column: 38, scope: !528)
!541 = !DILocation(line: 616, column: 59, scope: !528)
!542 = !DILocation(line: 616, column: 16, scope: !528)
!543 = distinct !DISubprogram(scope: !195, file: !461, line: 1771, type: !196, scopeLine: 1771, flags: DIFlagPrototyped, spFlags: DISPFlagDefinition, unit: !90)
!544 = !DILocation(line: 1772, column: 5, scope: !543)
!545 = !DILocation(line: 1772, column: 6, scope: !543)
!546 = !DILocation(line: 1772, column: 39, scope: !543)
!547 = !DILocation(line: 1772, column: 51, scope: !543)
!548 = !DILocation(line: 0, scope: !543, isImplicitCode: true)
!549 = distinct !DISubprogram(scope: !195, file: !550, line: 15, type: !196, scopeLine: 15, flags: DIFlagPrototyped, spFlags: DISPFlagDefinition, unit: !90)
!550 = !DIFile(filename: "illegal_argument_exception.cj", directory: "std.core")
!551 = !DILocation(line: 0, scope: !549, isImplicitCode: true)
!552 = !DILocation(line: 16, column: 9, scope: !549)
!553 = distinct !DISubprogram(scope: !195, file: !461, line: 666, type: !196, scopeLine: 666, flags: DIFlagPrototyped, spFlags: DISPFlagDefinition, unit: !90)
!554 = !DILocation(line: 0, scope: !553, isImplicitCode: true)
!555 = !DILocation(line: 667, column: 25, scope: !553)
!556 = !DILocation(line: 667, column: 21, scope: !553)
!557 = !DILocation(line: 668, column: 13, scope: !553)
!558 = !DILocation(line: 672, column: 23, scope: !553)
!559 = !DILocation(line: 672, column: 19, scope: !553)
!560 = !DILocation(line: 673, column: 13, scope: !553)
!561 = !DILocation(line: 672, column: 9, scope: !553)
!562 = !DILocation(line: 677, column: 13, scope: !553)
!563 = !DILocation(line: 677, column: 31, scope: !553)
!564 = !DILocation(line: 677, column: 9, scope: !553)
!565 = !DILocation(line: 678, column: 24, scope: !553)
!566 = !DILocation(line: 678, column: 20, scope: !553)
!567 = !DILocation(line: 678, column: 13, scope: !553)
!568 = !DILocation(line: 684, column: 24, scope: !553)
!569 = !DILocation(line: 684, column: 16, scope: !553)
!570 = !DILocation(line: 675, column: 13, scope: !553)
!571 = distinct !DISubprogram(scope: !195, file: !461, line: 653, type: !196, scopeLine: 653, flags: DIFlagPrototyped, spFlags: DISPFlagDefinition, unit: !90)
!572 = !{i32 0, %"record.std.core:Array<T>" undef}
!573 = !DILocation(line: 0, scope: !571, isImplicitCode: true)
!574 = !DILocation(line: 654, column: 9, scope: !571)
!575 = !DILocation(line: 654, column: 24, scope: !571)
!576 = !DILocation(line: 654, column: 50, scope: !571)
!577 = !DILocation(line: 654, column: 42, scope: !571)
!578 = distinct !DISubprogram(scope: !195, file: !461, line: 1762, type: !196, scopeLine: 1762, flags: DIFlagPrototyped, spFlags: DISPFlagDefinition, unit: !90)
!579 = !DILocation(line: 1764, column: 5, scope: !578)
!580 = !DILocation(line: 1764, column: 6, scope: !578)
!581 = !DILocation(line: 1764, column: 39, scope: !578)
!582 = !DILocation(line: 1764, column: 37, scope: !578)
!583 = !DILocation(line: 1764, column: 110, scope: !578)
!584 = !DILocation(line: 1764, column: 132, scope: !578)
!585 = !DILocation(line: 1764, column: 144, scope: !578)
!586 = !DILocation(line: 0, scope: !578, isImplicitCode: true)
!587 = distinct !DISubprogram(scope: !461, file: !461, line: 607, type: !196, scopeLine: 607, flags: DIFlagArtificial | DIFlagPrototyped, spFlags: DISPFlagLocalToUnit | DISPFlagDefinition | DISPFlagOptimized, unit: !90)
!588 = !{i32 0, %"record.std.core:Range<Int64>" undef}
!589 = !DILocation(line: 607, column: 13, scope: !587)
!590 = distinct !DISubprogram(scope: !461, file: !461, line: 612, type: !196, scopeLine: 612, flags: DIFlagArtificial | DIFlagPrototyped, spFlags: DISPFlagLocalToUnit | DISPFlagDefinition | DISPFlagOptimized, unit: !90)
!591 = !{i32 0, %"record.std.core:Array<T>" undef, i32 1, %"record.std.core:Range<Int64>" undef}
!592 = !DILocation(line: 612, column: 13, scope: !590)
!593 = distinct !DISubprogram(scope: !195, file: !461, line: 98, type: !196, scopeLine: 98, flags: DIFlagPrototyped, spFlags: DISPFlagDefinition, unit: !90)
!594 = !DILocation(line: 0, scope: !593, isImplicitCode: true)
!595 = !DILocation(line: 99, column: 9, scope: !593)
!596 = !DILocation(line: 100, column: 23, scope: !593)
!597 = !DILocation(line: 100, column: 9, scope: !593)
!598 = !DILocation(line: 101, column: 9, scope: !593)
!599 = distinct !DISubprogram(scope: !195, file: !461, line: 859, type: !196, scopeLine: 859, flags: DIFlagPrototyped, spFlags: DISPFlagDefinition, unit: !90)
!600 = !{i32 1, %"record.std.core:Array<T>" undef, i32 2, %"record.std.core:Array<T>" undef}
!601 = !DILocation(line: 860, column: 13, scope: !599)
!602 = !DILocation(line: 860, column: 9, scope: !599)
!603 = !DILocation(line: 0, scope: !599, isImplicitCode: true)
!604 = !DILocation(line: 863, column: 13, scope: !599)
!605 = !DILocation(line: 863, column: 9, scope: !599)
!606 = !DILocation(line: 864, column: 13, scope: !599)
!607 = !DILocation(line: 866, column: 13, scope: !599)
!608 = !DILocation(line: 866, column: 9, scope: !599)
!609 = !DILocation(line: 867, column: 13, scope: !599)
!610 = !DILocation(line: 869, column: 25, scope: !599)
!611 = !DILocation(line: 869, column: 13, scope: !599)
!612 = !DILocation(line: 869, column: 9, scope: !599)
!613 = !DILocation(line: 870, column: 13, scope: !599)
!614 = !DILocation(line: 872, column: 25, scope: !599)
!615 = !DILocation(line: 872, column: 13, scope: !599)
!616 = !DILocation(line: 872, column: 9, scope: !599)
!617 = !DILocation(line: 873, column: 13, scope: !599)
!618 = !DILocation(line: 875, column: 23, scope: !599)
!619 = !DILocation(line: 875, column: 13, scope: !599)
!620 = !DILocation(line: 875, column: 9, scope: !599)
!621 = !DILocation(line: 876, column: 13, scope: !599)
!622 = !DILocation(line: 878, column: 13, scope: !599)
!623 = !DILocation(line: 878, column: 9, scope: !599)
!624 = !DILocation(line: 879, column: 34, scope: !599)
!625 = !DILocation(line: 879, column: 46, scope: !599)
!626 = !DILocation(line: 879, column: 89, scope: !599)
!627 = !DILocation(line: 879, column: 102, scope: !599)
!628 = !DILocation(line: 879, column: 68, scope: !599)
!629 = !DILocation(line: 879, column: 13, scope: !599)
!630 = !DILocation(line: 882, column: 35, scope: !599)
!631 = !DILocation(line: 882, column: 48, scope: !599)
!632 = !DILocation(line: 882, column: 60, scope: !599)
!633 = !DILocation(line: 882, column: 83, scope: !599)
!634 = !DILocation(line: 882, column: 9, scope: !599)
!635 = !DILocation(line: 875, column: 56, scope: !599)
!636 = !DILocation(line: 875, column: 46, scope: !599)
!637 = !DILocation(line: 866, column: 29, scope: !599)
!638 = distinct !DISubprogram(scope: !195, file: !441, line: 77, type: !196, scopeLine: 77, flags: DIFlagPrototyped, spFlags: DISPFlagDefinition, unit: !90)
!639 = !DILocation(line: 78, column: 20, scope: !638)
!640 = !DILocation(line: 0, scope: !638, isImplicitCode: true)
!641 = distinct !DISubprogram(scope: !461, file: !461, line: 864, type: !196, scopeLine: 864, flags: DIFlagArtificial | DIFlagPrototyped, spFlags: DISPFlagLocalToUnit | DISPFlagDefinition | DISPFlagOptimized, unit: !90)
!642 = !DILocation(line: 864, column: 13, scope: !641)
!643 = distinct !DISubprogram(scope: !461, file: !461, line: 867, type: !196, scopeLine: 867, flags: DIFlagArtificial | DIFlagPrototyped, spFlags: DISPFlagLocalToUnit | DISPFlagDefinition | DISPFlagOptimized, unit: !90)
!644 = !DILocation(line: 867, column: 13, scope: !643)
!645 = distinct !DISubprogram(scope: !461, file: !461, line: 870, type: !196, scopeLine: 870, flags: DIFlagArtificial | DIFlagPrototyped, spFlags: DISPFlagLocalToUnit | DISPFlagDefinition | DISPFlagOptimized, unit: !90)
!646 = !DILocation(line: 870, column: 13, scope: !645)
!647 = distinct !DISubprogram(scope: !461, file: !461, line: 873, type: !196, scopeLine: 873, flags: DIFlagArtificial | DIFlagPrototyped, spFlags: DISPFlagLocalToUnit | DISPFlagDefinition | DISPFlagOptimized, unit: !90)
!648 = !DILocation(line: 873, column: 13, scope: !647)
!649 = distinct !DISubprogram(scope: !461, file: !461, line: 876, type: !196, scopeLine: 876, flags: DIFlagArtificial | DIFlagPrototyped, spFlags: DISPFlagLocalToUnit | DISPFlagDefinition | DISPFlagOptimized, unit: !90)
!650 = !{i32 0, %"record.std.core:Array<T>" undef, i32 1, %"record.std.core:Array<T>" undef}
!651 = !DILocation(line: 876, column: 13, scope: !649)
!652 = distinct !DISubprogram(scope: !195, file: !461, line: 98, type: !196, scopeLine: 98, flags: DIFlagPrototyped, spFlags: DISPFlagDefinition, unit: !90)
!653 = !DILocation(line: 0, scope: !652, isImplicitCode: true)
!654 = !DILocation(line: 99, column: 9, scope: !652)
!655 = !DILocation(line: 100, column: 23, scope: !652)
!656 = !DILocation(line: 100, column: 9, scope: !652)
!657 = !DILocation(line: 101, column: 9, scope: !652)
!658 = distinct !DISubprogram(scope: !195, file: !490, line: 24, type: !196, scopeLine: 24, flags: DIFlagPrototyped, spFlags: DISPFlagDefinition, unit: !90)
!659 = !DILocation(line: 0, scope: !658, isImplicitCode: true)
!660 = !DILocation(line: 25, column: 13, scope: !658)
!661 = !DILocation(line: 25, column: 9, scope: !658)
!662 = !DILocation(line: 26, column: 13, scope: !658)
!663 = !DILocation(line: 28, column: 9, scope: !658)
!664 = !DILocation(line: 29, column: 9, scope: !658)
!665 = !DILocation(line: 30, column: 9, scope: !658)
!666 = !DILocation(line: 31, column: 9, scope: !658)
!667 = !DILocation(line: 32, column: 9, scope: !658)
!668 = !DILocation(line: 33, column: 9, scope: !658)
!669 = distinct !DISubprogram(scope: !490, file: !490, line: 26, type: !196, scopeLine: 26, flags: DIFlagArtificial | DIFlagPrototyped, spFlags: DISPFlagLocalToUnit | DISPFlagDefinition | DISPFlagOptimized, unit: !90)
!670 = !DILocation(line: 26, column: 13, scope: !669)
!671 = distinct !DISubprogram(scope: !195, file: !490, line: 41, type: !196, scopeLine: 41, flags: DIFlagPrototyped, spFlags: DISPFlagDefinition, unit: !90)
!672 = !DILocation(line: 0, scope: !671, isImplicitCode: true)
!673 = !DILocation(line: 42, column: 13, scope: !671)
!674 = !DILocation(line: 42, column: 9, scope: !671)
!675 = !DILocation(line: 43, column: 17, scope: !671)
!676 = !DILocation(line: 43, column: 13, scope: !671)
!677 = !DILocation(line: 44, column: 24, scope: !671)
!678 = !DILocation(line: 44, column: 32, scope: !671)
!679 = !DILocation(line: 46, column: 20, scope: !671)
!680 = !DILocation(line: 46, column: 28, scope: !671)
!681 = !DILocation(line: 48, column: 17, scope: !671)
!682 = !DILocation(line: 48, column: 13, scope: !671)
!683 = !DILocation(line: 49, column: 24, scope: !671)
!684 = !DILocation(line: 49, column: 33, scope: !671)
!685 = !DILocation(line: 51, column: 20, scope: !671)
!686 = !DILocation(line: 51, column: 29, scope: !671)
!687 = distinct !DISubprogram(scope: !195, file: !688, line: 52, type: !196, scopeLine: 52, flags: DIFlagPrototyped, spFlags: DISPFlagDefinition, unit: !90)
!688 = !DIFile(filename: "iterator.cj", directory: "std.core")
!689 = !DILocation(line: 0, scope: !687, isImplicitCode: true)
!690 = !DILocation(line: 52, column: 12, scope: !687)
!691 = distinct !DISubprogram(scope: !195, file: !688, line: 52, type: !196, scopeLine: 52, flags: DIFlagPrototyped, spFlags: DISPFlagDefinition, unit: !90)
!692 = !DILocation(line: 0, scope: !691, isImplicitCode: true)
!693 = !DILocation(line: 52, column: 12, scope: !691)
!694 = distinct !DISubprogram(scope: !195, file: !688, line: 52, type: !196, scopeLine: 52, flags: DIFlagPrototyped, spFlags: DISPFlagDefinition, unit: !90)
!695 = !DILocation(line: 0, scope: !694, isImplicitCode: true)
!696 = !DILocation(line: 52, column: 12, scope: !694)
!697 = distinct !DISubprogram(scope: !195, file: !441, line: 77, type: !196, scopeLine: 77, flags: DIFlagPrototyped, spFlags: DISPFlagDefinition, unit: !90)
!698 = !DILocation(line: 78, column: 20, scope: !697)
!699 = !DILocation(line: 0, scope: !697, isImplicitCode: true)
!700 = !{i32 2, %"record.std.core:String" undef}
