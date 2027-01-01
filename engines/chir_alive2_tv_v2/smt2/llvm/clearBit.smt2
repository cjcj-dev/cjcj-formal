; CHIR translation llvm @_CN6corpus8clearBitHml clearBit
; class 0 return, 1 arithmetic, 2 overflow, 3 incomplete
(set-logic QF_BV)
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
 (let (($x552 (and true (not (bvuge arg1 (_ bv64 64))))))
 (let ((?x518 (ite $x552 (_ bv0 2) (ite (and true (bvuge arg1 (_ bv64 64))) (_ bv1 2) (_ bv3 2)))))
 (= src.class ?x518))))
(assert
 (let ((?x530 (bvshl (_ bv1 64) arg1)))
 (let ((?x51 (bvnot ?x530)))
 (let ((?x544 (bvand arg0 ?x51)))
 (let (($x552 (and true (not (bvuge arg1 (_ bv64 64))))))
 (let ((?x667 (ite $x552 ?x544 (_ bv0 64))))
 (= src.value ?x667)))))))
(assert
 (= src.invalid (or (= src.class (_ bv3 2)))))
(assert
 (let (($x536 (or (not (= ((_ extract 63 7) arg1) (_ bv0 57))) (bvule (_ bv64 7) ((_ extract 6 0) arg1)))))
 (let (($x524 (not $x536)))
 (let (($x630 (bvsle (_ bv0 64) arg1)))
 (let (($x542 (and $x536 $x630)))
 (let (($x425 (and $x536 (not $x630))))
 (let ((?x391 (ite $x425 (_ bv1 2) (ite $x542 (_ bv1 2) (ite $x524 (_ bv0 2) (_ bv3 2))))))
 (= dst.class ?x391))))))))
(assert
 (let ((?x285 (bvand arg0 (bvxor (bvshl (_ bv1 64) arg1) (_ bv18446744073709551615 64)))))
 (let (($x536 (or (not (= ((_ extract 63 7) arg1) (_ bv0 57))) (bvule (_ bv64 7) ((_ extract 6 0) arg1)))))
 (let (($x524 (not $x536)))
 (let ((?x504 (ite $x524 ?x285 (_ bv0 64))))
 (= dst.value ?x504))))))
(assert
 (let (($x536 (or (not (= ((_ extract 63 7) arg1) (_ bv0 57))) (bvule (_ bv64 7) ((_ extract 6 0) arg1)))))
 (let (($x524 (not $x536)))
 (let (($x71 (and $x524 false)))
 (let (($x637 (bvuge arg1 (_ bv64 64))))
 (let (($x533 (and $x524 $x637)))
 (let (($x475 (= dst.class (_ bv3 2))))
 (= dst.invalid (or $x475 $x533 $x71 $x71)))))))))
(assert
 (let (($x631 (= dst.class (_ bv0 2))))
(let (($x502 (= src.class (_ bv0 2))))
(or src.invalid dst.invalid (and (distinct src.class dst.class) true) (and $x502 $x631 (and (distinct src.value dst.value) true))))))
(check-sat)
