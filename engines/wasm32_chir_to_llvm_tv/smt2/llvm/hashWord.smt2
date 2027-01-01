; Wasm translation wasm32-js llvm @_CN6corpus8hashWordHl hashWord
; class 0 return, 1 arithmetic, 2 overflow, 3 incomplete
(set-logic QF_UFBV)
; benchmark generated from python API
(set-info :status unknown)
(declare-fun src.class () (_ BitVec 2))
(declare-fun arg0 () (_ BitVec 64))
(declare-fun src.value () (_ BitVec 64))
(declare-fun src.invalid () Bool)
(declare-fun dst.class () (_ BitVec 2))
(declare-fun dst.value () (_ BitVec 64))
(declare-fun dst.invalid () Bool)
(assert
 (let ((?x315 (ite true (_ bv0 2) (_ bv3 2))))
 (= src.class ?x315)))
(assert
 (let ((?x362 (ite true arg0 (_ bv0 64))))
 (= src.value ?x362)))
(assert
 (= src.invalid (or (= src.class (_ bv3 2)))))
(assert
 (let ((?x315 (ite true (_ bv0 2) (_ bv3 2))))
 (= dst.class ?x315)))
(assert
 (let ((?x362 (ite true arg0 (_ bv0 64))))
 (= dst.value ?x362)))
(assert
 (let (($x359 (and true false)))
 (let (($x273 (= dst.class (_ bv3 2))))
 (= dst.invalid (or $x273 $x359 $x359 $x359 $x359)))))
(assert
 (let (($x147 (= dst.class (_ bv0 2))))
(let (($x324 (= src.class (_ bv0 2))))
(or src.invalid dst.invalid (and (distinct src.class dst.class) true) (and $x324 $x147 (and (distinct src.value dst.value) true))))))
(check-sat)
