; Wave 32 wasm32-js llvm @_CN4wave7topBitsHll topBits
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
 (let ((?x701 (ite true (_ bv0 2) (_ bv3 2))))
 (= src.class ?x701)))
(assert
 (let ((?x1110 (ite (bvsgt (_ bv0 64) (bvand arg0 arg1)) (_ bv1 1) (_ bv0 1))))
 (let ((?x787 (ite true ?x1110 (_ bv0 1))))
 (= src.value ?x787))))
(assert
 (= src.invalid (or (= src.class (_ bv3 2)))))
(assert
 (let ((?x701 (ite true (_ bv0 2) (_ bv3 2))))
 (= dst.class ?x701)))
(assert
 (let ((?x1110 (ite (bvsgt (_ bv0 64) (bvand arg0 arg1)) (_ bv1 1) (_ bv0 1))))
 (let ((?x787 (ite true ?x1110 (_ bv0 1))))
 (= dst.value ?x787))))
(assert
 (let (($x365 (and true false)))
 (let (($x1055 (= dst.class (_ bv3 2))))
 (= dst.invalid (or $x1055 $x365 $x365 $x365 $x365)))))
(assert
 (let (($x641 (= dst.class (_ bv0 2))))
(let (($x1168 (= src.class (_ bv0 2))))
(or src.invalid dst.invalid (and (distinct src.class dst.class) true) (and $x1168 $x641 (and (distinct src.value dst.value) true))))))
(check-sat)
