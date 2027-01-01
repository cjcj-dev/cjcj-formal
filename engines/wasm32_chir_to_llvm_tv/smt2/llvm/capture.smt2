; Wasm translation wasm32-js llvm @_CN6corpus7captureHii capture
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
 (let ((?x68 (ite true (_ bv0 2) (_ bv3 2))))
 (= src.class ?x68)))
(assert
 (let ((?x42 (bvadd arg1 arg0)))
 (let ((?x111 (ite true ?x42 (_ bv0 32))))
 (= src.value ?x111))))
(assert
 (= src.invalid (or (= src.class (_ bv3 2)))))
(assert
 (let ((?x68 (ite true (_ bv0 2) (_ bv3 2))))
 (= dst.class ?x68)))
(assert
 (let ((?x42 (bvadd arg1 arg0)))
 (let ((?x111 (ite true ?x42 (_ bv0 32))))
 (= dst.value ?x111))))
(assert
 (let (($x17 (and true false)))
 (let (($x222 (= dst.class (_ bv3 2))))
 (= dst.invalid (or $x222 $x17 $x17 $x17 $x17)))))
(assert
 (let (($x22 (= dst.class (_ bv0 2))))
(let (($x79 (= src.class (_ bv0 2))))
(or src.invalid dst.invalid (and (distinct src.class dst.class) true) (and $x79 $x22 (and (distinct src.value dst.value) true))))))
(check-sat)
