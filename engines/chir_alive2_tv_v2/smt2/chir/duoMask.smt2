; CHIR translation chir @_CN6corpus7duoMaskHRNY_3DuoItEb duoMask
; class 0 return, 1 arithmetic, 2 overflow, 3 incomplete
(set-logic QF_BV)
; benchmark generated from python API
(set-info :status unknown)
(declare-fun arg0.base () (_ BitVec 64))
(declare-fun arg1 () (_ BitVec 1))
(declare-fun src.class () (_ BitVec 2))
(declare-fun arg0.image () (_ BitVec 32))
(declare-fun src.value () (_ BitVec 16))
(declare-fun src.invalid () Bool)
(declare-fun dst.class () (_ BitVec 2))
(declare-fun dst.value () (_ BitVec 16))
(declare-fun dst.invalid () Bool)
(assert
 (and (distinct arg0.base (_ bv0 64)) true))
(assert
 (= (bvand arg0.base (_ bv1 64)) (_ bv0 64)))
(assert
 (bvule arg0.base (_ bv18446744073709551611 64)))
(assert
 (let (($x634 (= arg1 (_ bv1 1))))
 (let ((?x39 (ite $x634 (_ bv0 2) (_ bv3 2))))
 (let (($x390 (not $x634)))
 (let ((?x297 (ite $x390 (_ bv0 2) ?x39)))
 (= src.class ?x297))))))
(assert
 (let ((?x674 ((_ extract 31 16) arg0.image)))
 (let ((?x383 (bvand ?x674 (_ bv255 16))))
 (let (($x634 (= arg1 (_ bv1 1))))
 (let (($x390 (not $x634)))
 (let ((?x597 (ite $x390 ?x383 (ite $x634 (bvand ((_ extract 15 0) arg0.image) (_ bv255 16)) (_ bv0 16)))))
 (= src.value ?x597)))))))
(assert
 (= src.invalid (or (= src.class (_ bv3 2)))))
(assert
 (let (($x634 (= arg1 (_ bv1 1))))
 (let ((?x78 (ite $x634 (_ bv0 2) (ite (not $x634) (_ bv0 2) (_ bv3 2)))))
 (= dst.class ?x78))))
(assert
 (let ((?x744 ((_ extract 15 0) arg0.image)))
 (let ((?x554 (bvand ?x744 (_ bv255 16))))
 (let (($x634 (= arg1 (_ bv1 1))))
 (let ((?x59 (ite $x634 ?x554 (ite (not $x634) (bvand ((_ extract 31 16) arg0.image) (_ bv255 16)) (_ bv0 16)))))
 (= dst.value ?x59))))))
(assert
 (= dst.invalid (or (= dst.class (_ bv3 2)))))
(assert
 (let (($x432 (= dst.class (_ bv0 2))))
(let (($x359 (= src.class (_ bv0 2))))
(or src.invalid dst.invalid (and (distinct src.class dst.class) true) (and $x359 $x432 (and (distinct src.value dst.value) true))))))
(check-sat)
