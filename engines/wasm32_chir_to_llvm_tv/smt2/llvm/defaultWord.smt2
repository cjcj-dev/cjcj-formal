; Wasm translation wasm32-js llvm @_CN6corpus11defaultWordHl defaultWord
; class 0 return, 1 arithmetic, 2 overflow, 3 incomplete
(set-logic QF_UFBV)
; benchmark generated from python API
(set-info :status unknown)
(declare-fun src.class () (_ BitVec 2))
(declare-fun hasher.write ((_ BitVec 64) (_ BitVec 64)) (_ BitVec 64))
(declare-fun arg0 () (_ BitVec 64))
(declare-fun src.value () (_ BitVec 64))
(declare-fun src.invalid () Bool)
(declare-fun dst.class () (_ BitVec 2))
(declare-fun dst.value () (_ BitVec 64))
(declare-fun dst.invalid () Bool)
(assert
 (let ((?x117 (ite true (_ bv0 2) (_ bv3 2))))
 (= src.class ?x117)))
(assert
 (let ((?x55 (hasher.write (_ bv0 64) arg0)))
 (let ((?x38 (ite true ?x55 (_ bv0 64))))
 (= src.value ?x38))))
(assert
 (= src.invalid (or (= src.class (_ bv3 2)))))
(assert
 (let ((?x117 (ite true (_ bv0 2) (_ bv3 2))))
 (= dst.class ?x117)))
(assert
 (let ((?x55 (hasher.write (_ bv0 64) arg0)))
 (let ((?x38 (ite true ?x55 (_ bv0 64))))
 (= dst.value ?x38))))
(assert
 (let (($x17 (and true false)))
 (let (($x363 (= dst.class (_ bv3 2))))
 (let (($x340 (or $x363 $x17 $x17 $x17 $x17 $x17 $x17 $x17 $x17 $x17 $x17 $x17 $x17 $x17 $x17 $x17 $x17 $x17 $x17 $x17 $x17 $x17 $x17 $x17 $x17 $x17 $x17 $x17 $x17 $x17 $x17 $x17 $x17 $x17 $x17 $x17)))
 (= dst.invalid $x340)))))
(assert
 (let (($x294 (= dst.class (_ bv0 2))))
(let (($x35 (= src.class (_ bv0 2))))
(or src.invalid dst.invalid (and (distinct src.class dst.class) true) (and $x35 $x294 (and (distinct src.value dst.value) true))))))
(check-sat)
