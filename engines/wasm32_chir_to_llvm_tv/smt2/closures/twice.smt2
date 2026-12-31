; Wave 32 wasm32-js closures @_CN4wave5twiceHll twice
; class 0 return, 1 arithmetic, 2 overflow, 3 incomplete
(set-logic QF_UFBV)
; benchmark generated from python API
(set-info :status unknown)
(declare-fun src.class () (_ BitVec 2))
(declare-fun arg1 () (_ BitVec 64))
(declare-fun arg0 () (_ BitVec 64))
(declare-fun src.value () (_ BitVec 64))
(declare-fun src.invalid () Bool)
(declare-fun dst.class () (_ BitVec 2))
(declare-fun dst.value () (_ BitVec 64))
(declare-fun dst.invalid () Bool)
(assert
 (let ((?x544 (ite true (_ bv0 2) (_ bv3 2))))
 (= src.class ?x544)))
(assert
 (let ((?x1085 (bvadd (bvmul (bvadd (bvmul arg0 (_ bv3 64)) arg1) (_ bv3 64)) arg1)))
 (let ((?x623 (ite true ?x1085 (_ bv0 64))))
 (= src.value ?x623))))
(assert
 (= src.invalid (or (= src.class (_ bv3 2)))))
(assert
 (let ((?x544 (ite true (_ bv0 2) (_ bv3 2))))
 (= dst.class ?x544)))
(assert
 (let ((?x1085 (bvadd (bvmul (bvadd (bvmul arg0 (_ bv3 64)) arg1) (_ bv3 64)) arg1)))
 (let ((?x623 (ite true ?x1085 (_ bv0 64))))
 (= dst.value ?x623))))
(assert
 (let (($x365 (and true false)))
 (let (($x77 (= dst.class (_ bv3 2))))
 (= dst.invalid (or $x77 $x365 $x365 $x365 $x365)))))
(assert
 (let (($x413 (= dst.class (_ bv0 2))))
(let (($x152 (= src.class (_ bv0 2))))
(or src.invalid dst.invalid (and (distinct src.class dst.class) true) (and $x152 $x413 (and (distinct src.value dst.value) true))))))
(check-sat)
