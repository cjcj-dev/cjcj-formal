; Wasm translation wasm32-js llvm @_CN6corpus10joinHalvesHjj joinHalves
; class 0 return, 1 arithmetic, 2 overflow, 3 incomplete
(set-logic QF_UFBV)
; benchmark generated from python API
(set-info :status unknown)
(declare-fun src.class () (_ BitVec 2))
(declare-fun arg1 () (_ BitVec 32))
(declare-fun arg0 () (_ BitVec 32))
(declare-fun src.value () (_ BitVec 64))
(declare-fun src.invalid () Bool)
(declare-fun dst.class () (_ BitVec 2))
(declare-fun dst.value () (_ BitVec 64))
(declare-fun dst.invalid () Bool)
(assert
 (let (($x275 (and true (not (bvuge (_ bv32 64) (_ bv64 64))))))
 (let ((?x324 (ite $x275 (_ bv0 2) (ite (and true (bvuge (_ bv32 64) (_ bv64 64))) (_ bv1 2) (_ bv3 2)))))
 (= src.class ?x324))))
(assert
 (let ((?x146 (bvor (bvshl ((_ zero_extend 32) arg0) (_ bv32 64)) ((_ zero_extend 32) arg1))))
 (let (($x275 (and true (not (bvuge (_ bv32 64) (_ bv64 64))))))
 (let ((?x147 (ite $x275 ?x146 (_ bv0 64))))
 (= src.value ?x147)))))
(assert
 (= src.invalid (or (= src.class (_ bv3 2)))))
(assert
 (let ((?x210 (ite true (_ bv0 2) (_ bv3 2))))
 (= dst.class ?x210)))
(assert
 (let ((?x146 (bvor (bvshl ((_ zero_extend 32) arg0) (_ bv32 64)) ((_ zero_extend 32) arg1))))
 (let ((?x299 (ite true ?x146 (_ bv0 64))))
 (= dst.value ?x299))))
(assert
 (let (($x359 (and true false)))
 (let (($x56 (bvuge (_ bv32 64) (_ bv64 64))))
 (let (($x344 (and true $x56)))
 (let (($x39 (= dst.class (_ bv3 2))))
 (= dst.invalid (or $x39 $x344 $x359 $x359 $x359 $x359)))))))
(assert
 (let (($x32 (= dst.class (_ bv0 2))))
(let (($x317 (= src.class (_ bv0 2))))
(or src.invalid dst.invalid (and (distinct src.class dst.class) true) (and $x317 $x32 (and (distinct src.value dst.value) true))))))
(check-sat)
