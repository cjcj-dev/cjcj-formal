; Wasm translation wasm32-js llvm @_CN6corpus10nativeHighHq nativeHigh
; class 0 return, 1 arithmetic, 2 overflow, 3 incomplete
(set-logic QF_UFBV)
; benchmark generated from python API
(set-info :status unknown)
(declare-fun src.class () (_ BitVec 2))
(declare-fun arg0 () (_ BitVec 32))
(declare-fun src.value () (_ BitVec 64))
(declare-fun src.invalid () Bool)
(declare-fun dst.class () (_ BitVec 2))
(declare-fun dst.value () (_ BitVec 64))
(declare-fun dst.invalid () Bool)
(assert
 (let ((?x1606 (ite true (_ bv0 2) (_ bv3 2))))
 (= src.class ?x1606)))
(assert
 (let ((?x1245 ((_ sign_extend 32) arg0)))
 (let ((?x885 (ite true ?x1245 (_ bv0 64))))
 (= src.value ?x885))))
(assert
 (= src.invalid (or (= src.class (_ bv3 2)))))
(assert
 (let ((?x1606 (ite true (_ bv0 2) (_ bv3 2))))
 (= dst.class ?x1606)))
(assert
 (let ((?x1245 ((_ sign_extend 32) arg0)))
 (let ((?x885 (ite true ?x1245 (_ bv0 64))))
 (= dst.value ?x885))))
(assert
 (let (($x359 (and true false)))
 (let (($x1439 (= dst.class (_ bv3 2))))
 (= dst.invalid (or $x1439 $x359 $x359 $x359 $x359)))))
(assert
 (let (($x1714 (= dst.class (_ bv0 2))))
(let (($x1374 (= src.class (_ bv0 2))))
(or src.invalid dst.invalid (and (distinct src.class dst.class) true) (and $x1374 $x1714 (and (distinct src.value dst.value) true))))))
(check-sat)
