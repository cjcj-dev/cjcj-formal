; Wasm translation wasm32-js llvm @_CN6corpus10toggleWideHmh toggleWide
; class 0 return, 1 arithmetic, 2 overflow, 3 incomplete
(set-logic QF_UFBV)
; benchmark generated from python API
(set-info :status unknown)
(declare-fun arg1 () (_ BitVec 8))
(declare-fun src.class () (_ BitVec 2))
(declare-fun arg0 () (_ BitVec 64))
(declare-fun src.value () (_ BitVec 64))
(declare-fun src.invalid () Bool)
(declare-fun dst.class () (_ BitVec 2))
(declare-fun dst.value () (_ BitVec 64))
(declare-fun dst.invalid () Bool)
(assert
 (let (($x704 (and true (not (bvuge arg1 (_ bv64 8))))))
 (let ((?x560 (ite $x704 (_ bv0 2) (ite (and true (bvuge arg1 (_ bv64 8))) (_ bv1 2) (_ bv3 2)))))
 (= src.class ?x560))))
(assert
 (let ((?x1023 (bvxor arg0 (bvshl (_ bv1 64) ((_ zero_extend 56) arg1)))))
 (let (($x704 (and true (not (bvuge arg1 (_ bv64 8))))))
 (let ((?x1085 (ite $x704 ?x1023 (_ bv0 64))))
 (= src.value ?x1085)))))
(assert
 (= src.invalid (or (= src.class (_ bv3 2)))))
(assert
 (let (($x721 (or (not (= ((_ extract 7 7) arg1) (_ bv0 1))) (bvule (_ bv64 7) ((_ extract 6 0) arg1)))))
 (let (($x113 (not $x721)))
 (let (($x735 (bvsle (_ bv0 8) arg1)))
 (let (($x594 (and $x721 $x735)))
 (let (($x496 (and $x721 (not $x735))))
 (let ((?x623 (ite $x496 (_ bv1 2) (ite $x594 (_ bv1 2) (ite $x113 (_ bv0 2) (_ bv3 2))))))
 (= dst.class ?x623))))))))
(assert
 (let ((?x1023 (bvxor arg0 (bvshl (_ bv1 64) ((_ zero_extend 56) arg1)))))
 (let (($x721 (or (not (= ((_ extract 7 7) arg1) (_ bv0 1))) (bvule (_ bv64 7) ((_ extract 6 0) arg1)))))
 (let (($x113 (not $x721)))
 (let ((?x468 (ite $x113 ?x1023 (_ bv0 64))))
 (= dst.value ?x468))))))
(assert
 (let (($x721 (or (not (= ((_ extract 7 7) arg1) (_ bv0 1))) (bvule (_ bv64 7) ((_ extract 6 0) arg1)))))
 (let (($x113 (not $x721)))
 (let (($x98 (and $x113 false)))
 (let (($x641 (and $x113 (bvuge ((_ zero_extend 56) arg1) (_ bv64 64)))))
 (let (($x507 (= dst.class (_ bv3 2))))
 (= dst.invalid (or $x507 $x641 $x98 $x98 $x98 $x98))))))))
(assert
 (let (($x469 (= dst.class (_ bv0 2))))
(let (($x727 (= src.class (_ bv0 2))))
(or src.invalid dst.invalid (and (distinct src.class dst.class) true) (and $x727 $x469 (and (distinct src.value dst.value) true))))))
(check-sat)
