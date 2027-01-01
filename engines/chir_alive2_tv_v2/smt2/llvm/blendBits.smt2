; CHIR translation llvm @_CN6corpus9blendBitsHjjj blendBits
; class 0 return, 1 arithmetic, 2 overflow, 3 incomplete
(set-logic QF_BV)
; benchmark generated from python API
(set-info :status unknown)
(declare-fun src.class () (_ BitVec 2))
(declare-fun arg2 () (_ BitVec 32))
(declare-fun arg1 () (_ BitVec 32))
(declare-fun arg0 () (_ BitVec 32))
(declare-fun src.value () (_ BitVec 32))
(declare-fun src.invalid () Bool)
(declare-fun dst.class () (_ BitVec 2))
(declare-fun dst.value () (_ BitVec 32))
(declare-fun dst.invalid () Bool)
(assert
 (let ((?x44 (ite true (_ bv0 2) (_ bv3 2))))
 (= src.class ?x44)))
(assert
 (let ((?x8 (bvand arg0 arg2)))
 (let ((?x11 (bvor ?x8 (bvand arg1 (bvnot arg2)))))
 (let ((?x65 (ite true ?x11 (_ bv0 32))))
 (= src.value ?x65)))))
(assert
 (= src.invalid (or (= src.class (_ bv3 2)))))
(assert
 (let ((?x44 (ite true (_ bv0 2) (_ bv3 2))))
 (= dst.class ?x44)))
(assert
 (let ((?x8 (bvand arg0 arg2)))
 (let ((?x15 (bvor ?x8 (bvand arg1 (bvxor arg2 (_ bv4294967295 32))))))
 (let ((?x59 (ite true ?x15 (_ bv0 32))))
 (= dst.value ?x59)))))
(assert
 (= dst.invalid (or (= dst.class (_ bv3 2)) (and true false) (and true false))))
(assert
 (let (($x34 (= dst.class (_ bv0 2))))
(let (($x27 (= src.class (_ bv0 2))))
(or src.invalid dst.invalid (and (distinct src.class dst.class) true) (and $x27 $x34 (and (distinct src.value dst.value) true))))))
(check-sat)
