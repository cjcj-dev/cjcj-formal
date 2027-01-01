; Wasm translation wasm32-js llvm @_CN6corpus8leftWideHll leftWide
; class 0 return, 1 arithmetic, 2 overflow, 3 incomplete
(set-logic QF_UFBV)
; benchmark generated from python API
(set-info :status unknown)
(declare-fun arg1 () (_ BitVec 64))
(declare-fun src.class () (_ BitVec 2))
(declare-fun arg0 () (_ BitVec 64))
(declare-fun src.value () (_ BitVec 64))
(declare-fun src.invalid () Bool)
(declare-fun dst.class () (_ BitVec 2))
(declare-fun dst.value () (_ BitVec 64))
(declare-fun dst.invalid () Bool)
(assert
 (let (($x337 (and true (not (bvuge arg1 (_ bv64 64))))))
 (let ((?x303 (ite $x337 (_ bv0 2) (ite (and true (bvuge arg1 (_ bv64 64))) (_ bv1 2) (_ bv3 2)))))
 (= src.class ?x303))))
(assert
 (let ((?x119 (bvshl arg0 arg1)))
 (let (($x337 (and true (not (bvuge arg1 (_ bv64 64))))))
 (let ((?x334 (ite $x337 ?x119 (_ bv0 64))))
 (= src.value ?x334)))))
(assert
 (= src.invalid (or (= src.class (_ bv3 2)))))
(assert
 (let (($x340 (or (not (= ((_ extract 63 7) arg1) (_ bv0 57))) (bvule (_ bv64 7) ((_ extract 6 0) arg1)))))
 (let (($x223 (not $x340)))
 (let (($x322 (bvsle (_ bv0 64) arg1)))
 (let (($x60 (and $x340 $x322)))
 (let (($x45 (and $x340 (not $x322))))
 (let ((?x105 (ite $x45 (_ bv1 2) (ite $x60 (_ bv1 2) (ite $x223 (_ bv0 2) (_ bv3 2))))))
 (= dst.class ?x105))))))))
(assert
 (let ((?x119 (bvshl arg0 arg1)))
 (let (($x340 (or (not (= ((_ extract 63 7) arg1) (_ bv0 57))) (bvule (_ bv64 7) ((_ extract 6 0) arg1)))))
 (let (($x223 (not $x340)))
 (let ((?x216 (ite $x223 ?x119 (_ bv0 64))))
 (= dst.value ?x216))))))
(assert
 (let (($x340 (or (not (= ((_ extract 63 7) arg1) (_ bv0 57))) (bvule (_ bv64 7) ((_ extract 6 0) arg1)))))
 (let (($x223 (not $x340)))
 (let (($x316 (and $x223 false)))
 (let (($x310 (bvuge arg1 (_ bv64 64))))
 (let (($x22 (and $x223 $x310)))
 (let (($x278 (= dst.class (_ bv3 2))))
 (= dst.invalid (or $x278 $x22 $x316 $x316 $x316 $x316)))))))))
(assert
 (let (($x306 (= dst.class (_ bv0 2))))
(let (($x342 (= src.class (_ bv0 2))))
(or src.invalid dst.invalid (and (distinct src.class dst.class) true) (and $x342 $x306 (and (distinct src.value dst.value) true))))))
(check-sat)
