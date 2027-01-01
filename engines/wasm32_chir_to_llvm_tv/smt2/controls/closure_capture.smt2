; Wasm translation wasm32-js llvm @_CN6corpus11maskClosureHmmm closure_capture
; class 0 return, 1 arithmetic, 2 overflow, 3 incomplete
(set-logic QF_UFBV)
; benchmark generated from python API
(set-info :status unknown)
(declare-fun src.class () (_ BitVec 2))
(declare-fun arg2 () (_ BitVec 64))
(declare-fun arg1 () (_ BitVec 64))
(declare-fun arg0 () (_ BitVec 64))
(declare-fun src.value () (_ BitVec 64))
(declare-fun src.invalid () Bool)
(declare-fun dst.class () (_ BitVec 2))
(declare-fun dst.value () (_ BitVec 64))
(declare-fun dst.invalid () Bool)
(assert
 (let ((?x1714 (ite true (_ bv0 2) (_ bv3 2))))
 (= src.class ?x1714)))
(assert
 (let ((?x300 (bvand arg0 arg1)))
 (let ((?x195 (bvxor ?x300 arg2)))
 (let ((?x1264 (ite true ?x195 (_ bv0 64))))
 (= src.value ?x1264)))))
(assert
 (= src.invalid (or (= src.class (_ bv3 2)))))
(assert
 (let ((?x1714 (ite true (_ bv0 2) (_ bv3 2))))
 (= dst.class ?x1714)))
(assert
 (let ((?x300 (bvand arg0 arg1)))
 (let ((?x1637 (bvxor ?x300 arg1)))
 (let ((?x1943 (ite true ?x1637 (_ bv0 64))))
 (= dst.value ?x1943)))))
(assert
 (let (($x359 (and true false)))
 (let (($x1040 (= dst.class (_ bv3 2))))
 (= dst.invalid (or $x1040 $x359 $x359 $x359 $x359)))))
(assert
 (let (($x1927 (= dst.class (_ bv0 2))))
 (let (($x1374 (= src.class (_ bv0 2))))
 (or src.invalid dst.invalid (and (distinct src.class dst.class) true) (and $x1374 $x1927 (and (distinct src.value dst.value) true))))))
(assert
 (not src.invalid))
(assert
 (and (distinct dst.class (_ bv3 2)) true))
(check-sat)
(get-model)
