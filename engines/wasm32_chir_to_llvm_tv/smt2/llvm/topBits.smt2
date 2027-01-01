; Wasm translation wasm32-js llvm @_CN6corpus7topBitsHll topBits
; class 0 return, 1 arithmetic, 2 overflow, 3 incomplete
(set-logic QF_UFBV)
; benchmark generated from python API
(set-info :status unknown)
(declare-fun src.class () (_ BitVec 2))
(declare-fun arg1 () (_ BitVec 64))
(declare-fun arg0 () (_ BitVec 64))
(declare-fun src.value () (_ BitVec 1))
(declare-fun src.invalid () Bool)
(declare-fun dst.class () (_ BitVec 2))
(declare-fun dst.value () (_ BitVec 1))
(declare-fun dst.invalid () Bool)
(assert
 (let ((?x20 (ite true (_ bv0 2) (_ bv3 2))))
 (= src.class ?x20)))
(assert
 (let ((?x1606 (ite (bvsgt (_ bv0 64) (bvand arg0 arg1)) (_ bv1 1) (_ bv0 1))))
 (let ((?x784 (ite true ?x1606 (_ bv0 1))))
 (= src.value ?x784))))
(assert
 (= src.invalid (or (= src.class (_ bv3 2)))))
(assert
 (let ((?x20 (ite true (_ bv0 2) (_ bv3 2))))
 (= dst.class ?x20)))
(assert
 (let ((?x1606 (ite (bvsgt (_ bv0 64) (bvand arg0 arg1)) (_ bv1 1) (_ bv0 1))))
 (let ((?x784 (ite true ?x1606 (_ bv0 1))))
 (= dst.value ?x784))))
(assert
 (let (($x365 (and true false)))
 (let (($x648 (= dst.class (_ bv3 2))))
 (= dst.invalid (or $x648 $x365 $x365 $x365 $x365)))))
(assert
 (let (($x641 (= dst.class (_ bv0 2))))
(let (($x491 (= src.class (_ bv0 2))))
(or src.invalid dst.invalid (and (distinct src.class dst.class) true) (and $x491 $x641 (and (distinct src.value dst.value) true))))))
(check-sat)
