; Wasm translation wasm32-js llvm @_CN6corpus9blendWideHmmm blendWide
; class 0 return, 1 arithmetic, 2 overflow, 3 incomplete
(set-logic QF_UFBV)
; benchmark generated from python API
(set-info :status unknown)
(declare-fun src.class () (_ BitVec 2))
(declare-fun arg2 () (_ BitVec 64))
(declare-fun arg1 () (_ BitVec 64))
(declare-fun arg0 () (_ BitVec 64))
(declare-fun src.value () (_ BitVec 64))
(declare-fun src.invalid () Bool)
(declare-fun dst.class () (_ BitVec 2))
(declare-fun dst.value () (_ BitVec 64))
(declare-fun dst.invalid () Bool)
(assert
 (let ((?x24 (ite true (_ bv0 2) (_ bv3 2))))
 (= src.class ?x24)))
(assert
 (let ((?x9 (bvand arg0 arg2)))
 (let ((?x12 (bvor ?x9 (bvand arg1 (bvnot arg2)))))
 (let ((?x25 (ite true ?x12 (_ bv0 64))))
 (= src.value ?x25)))))
(assert
 (= src.invalid (or (= src.class (_ bv3 2)))))
(assert
 (let ((?x24 (ite true (_ bv0 2) (_ bv3 2))))
 (= dst.class ?x24)))
(assert
 (let ((?x9 (bvand arg0 arg2)))
 (let ((?x16 (bvor ?x9 (bvand arg1 (bvxor arg2 (_ bv18446744073709551615 64))))))
 (let ((?x64 (ite true ?x16 (_ bv0 64))))
 (= dst.value ?x64)))))
(assert
 (let (($x17 (and true false)))
 (let (($x69 (= dst.class (_ bv3 2))))
 (= dst.invalid (or $x69 $x17 $x17 $x17 $x17)))))
(assert
 (let (($x67 (= dst.class (_ bv0 2))))
(let (($x45 (= src.class (_ bv0 2))))
(or src.invalid dst.invalid (and (distinct src.class dst.class) true) (and $x45 $x67 (and (distinct src.value dst.value) true))))))
(check-sat)
