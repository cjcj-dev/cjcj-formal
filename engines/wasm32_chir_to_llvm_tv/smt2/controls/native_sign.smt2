; Wasm translation wasm32-js llvm @_CN6corpus10nativeHighHq native_sign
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
 (let ((?x988 (ite true (_ bv0 2) (_ bv3 2))))
 (= src.class ?x988)))
(assert
 (let ((?x1245 ((_ sign_extend 32) arg0)))
 (let ((?x1374 (ite true ?x1245 (_ bv0 64))))
 (= src.value ?x1374))))
(assert
 (= src.invalid (or (= src.class (_ bv3 2)))))
(assert
 (let ((?x988 (ite true (_ bv0 2) (_ bv3 2))))
 (= dst.class ?x988)))
(assert
 (let ((?x1927 ((_ zero_extend 32) arg0)))
 (let ((?x1606 (ite true ?x1927 (_ bv0 64))))
 (= dst.value ?x1606))))
(assert
 (let (($x359 (and true false)))
 (let (($x1036 (= dst.class (_ bv3 2))))
 (= dst.invalid (or $x1036 $x359 $x359 $x359 $x359)))))
(assert
 (let (($x207 (= dst.class (_ bv0 2))))
 (let (($x1048 (= src.class (_ bv0 2))))
 (or src.invalid dst.invalid (and (distinct src.class dst.class) true) (and $x1048 $x207 (and (distinct src.value dst.value) true))))))
(assert
 (not src.invalid))
(assert
 (and (distinct dst.class (_ bv3 2)) true))
(check-sat)
(get-model)
