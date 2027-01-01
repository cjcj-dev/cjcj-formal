; Wasm translation wasm32-js closures @_CN6corpus7captureHii capture
; class 0 return, 1 arithmetic, 2 overflow, 3 incomplete
(set-logic QF_UFBV)
; benchmark generated from python API
(set-info :status unknown)
(declare-fun src.class () (_ BitVec 2))
(declare-fun arg0 () (_ BitVec 32))
(declare-fun arg1 () (_ BitVec 32))
(declare-fun src.value () (_ BitVec 32))
(declare-fun src.invalid () Bool)
(declare-fun dst.class () (_ BitVec 2))
(declare-fun dst.value () (_ BitVec 32))
(declare-fun dst.invalid () Bool)
(assert
 (let ((?x92 (ite true (_ bv0 2) (_ bv3 2))))
 (= src.class ?x92)))
(assert
 (let ((?x42 (bvadd arg1 arg0)))
 (let ((?x79 (ite true ?x42 (_ bv0 32))))
 (= src.value ?x79))))
(assert
 (= src.invalid (or (= src.class (_ bv3 2)))))
(assert
 (let ((?x92 (ite true (_ bv0 2) (_ bv3 2))))
 (= dst.class ?x92)))
(assert
 (let ((?x42 (bvadd arg1 arg0)))
 (let ((?x79 (ite true ?x42 (_ bv0 32))))
 (= dst.value ?x79))))
(assert
 (let (($x17 (and true false)))
 (let (($x80 (= dst.class (_ bv3 2))))
 (= dst.invalid (or $x80 $x17 $x17 $x17 $x17)))))
(assert
 (let (($x214 (= dst.class (_ bv0 2))))
(let (($x99 (= src.class (_ bv0 2))))
(or src.invalid dst.invalid (and (distinct src.class dst.class) true) (and $x99 $x214 (and (distinct src.value dst.value) true))))))
(check-sat)
