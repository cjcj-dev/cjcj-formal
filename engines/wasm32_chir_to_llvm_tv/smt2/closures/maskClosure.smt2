; Wasm translation wasm32-js closures @_CN6corpus11maskClosureHmmm maskClosure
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
 (let ((?x1939 (ite true (_ bv0 2) (_ bv3 2))))
 (= src.class ?x1939)))
(assert
 (let ((?x195 (bvxor (bvand arg0 arg1) arg2)))
 (let ((?x1941 (ite true ?x195 (_ bv0 64))))
 (= src.value ?x1941))))
(assert
 (= src.invalid (or (= src.class (_ bv3 2)))))
(assert
 (let ((?x1939 (ite true (_ bv0 2) (_ bv3 2))))
 (= dst.class ?x1939)))
(assert
 (let ((?x195 (bvxor (bvand arg0 arg1) arg2)))
 (let ((?x1941 (ite true ?x195 (_ bv0 64))))
 (= dst.value ?x1941))))
(assert
 (let (($x359 (and true false)))
 (let (($x114 (= dst.class (_ bv3 2))))
 (= dst.invalid (or $x114 $x359 $x359 $x359 $x359)))))
(assert
 (let (($x1944 (= dst.class (_ bv0 2))))
(let (($x1264 (= src.class (_ bv0 2))))
(or src.invalid dst.invalid (and (distinct src.class dst.class) true) (and $x1264 $x1944 (and (distinct src.value dst.value) true))))))
(check-sat)
