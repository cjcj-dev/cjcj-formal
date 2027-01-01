; Wasm translation wasm32-js closures @_CN6corpus5twiceHll twice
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
 (let ((?x605 (ite true (_ bv0 2) (_ bv3 2))))
 (= src.class ?x605)))
(assert
 (let ((?x809 (bvadd (bvmul (bvadd (bvmul arg0 (_ bv3 64)) arg1) (_ bv3 64)) arg1)))
 (let ((?x908 (ite true ?x809 (_ bv0 64))))
 (= src.value ?x908))))
(assert
 (= src.invalid (or (= src.class (_ bv3 2)))))
(assert
 (let ((?x605 (ite true (_ bv0 2) (_ bv3 2))))
 (= dst.class ?x605)))
(assert
 (let ((?x809 (bvadd (bvmul (bvadd (bvmul arg0 (_ bv3 64)) arg1) (_ bv3 64)) arg1)))
 (let ((?x908 (ite true ?x809 (_ bv0 64))))
 (= dst.value ?x908))))
(assert
 (let (($x365 (and true false)))
 (let (($x619 (= dst.class (_ bv3 2))))
 (= dst.invalid (or $x619 $x365 $x365 $x365 $x365)))))
(assert
 (let (($x152 (= dst.class (_ bv0 2))))
(let (($x597 (= src.class (_ bv0 2))))
(or src.invalid dst.invalid (and (distinct src.class dst.class) true) (and $x597 $x152 (and (distinct src.value dst.value) true))))))
(check-sat)
