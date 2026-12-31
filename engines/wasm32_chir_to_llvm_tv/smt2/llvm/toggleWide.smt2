; Wave 32 wasm32-js llvm @_CN4wave10toggleWideHmh toggleWide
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
 (let (($x540 (and true (not (bvuge arg1 (_ bv64 8))))))
 (let ((?x560 (ite $x540 (_ bv0 2) (ite (and true (bvuge arg1 (_ bv64 8))) (_ bv1 2) (_ bv3 2)))))
 (= src.class ?x560))))
(assert
 (let ((?x483 (bvxor arg0 (bvshl (_ bv1 64) ((_ zero_extend 56) arg1)))))
 (let (($x540 (and true (not (bvuge arg1 (_ bv64 8))))))
 (let ((?x1090 (ite $x540 ?x483 (_ bv0 64))))
 (= src.value ?x1090)))))
(assert
 (= src.invalid (or (= src.class (_ bv3 2)))))
(assert
 (let (($x838 (or (not (= ((_ extract 7 7) arg1) (_ bv0 1))) (bvule (_ bv64 7) ((_ extract 6 0) arg1)))))
 (let (($x745 (not $x838)))
 (let (($x1083 (bvsle (_ bv0 8) arg1)))
 (let (($x624 (and $x838 $x1083)))
 (let (($x431 (and $x838 (not $x1083))))
 (let ((?x626 (ite $x431 (_ bv1 2) (ite $x624 (_ bv1 2) (ite $x745 (_ bv0 2) (_ bv3 2))))))
 (= dst.class ?x626))))))))
(assert
 (let ((?x483 (bvxor arg0 (bvshl (_ bv1 64) ((_ zero_extend 56) arg1)))))
 (let (($x838 (or (not (= ((_ extract 7 7) arg1) (_ bv0 1))) (bvule (_ bv64 7) ((_ extract 6 0) arg1)))))
 (let (($x745 (not $x838)))
 (let ((?x468 (ite $x745 ?x483 (_ bv0 64))))
 (= dst.value ?x468))))))
(assert
 (let (($x838 (or (not (= ((_ extract 7 7) arg1) (_ bv0 1))) (bvule (_ bv64 7) ((_ extract 6 0) arg1)))))
 (let (($x745 (not $x838)))
 (let (($x98 (and $x745 false)))
 (let (($x641 (and $x745 (bvuge ((_ zero_extend 56) arg1) (_ bv64 64)))))
 (let (($x962 (= dst.class (_ bv3 2))))
 (= dst.invalid (or $x962 $x641 $x98 $x98 $x98 $x98))))))))
(assert
 (let (($x929 (= dst.class (_ bv0 2))))
(let (($x727 (= src.class (_ bv0 2))))
(or src.invalid dst.invalid (and (distinct src.class dst.class) true) (and $x727 $x929 (and (distinct src.value dst.value) true))))))
(check-sat)
