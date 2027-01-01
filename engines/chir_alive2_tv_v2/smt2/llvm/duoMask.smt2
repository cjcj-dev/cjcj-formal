; CHIR translation llvm @_CN6corpus7duoMaskHRNY_3DuoItEb duoMask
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
 (let ((?x520 (ite $x634 (_ bv0 2) (ite (not $x634) (_ bv0 2) (_ bv3 2)))))
 (= src.class ?x520))))
(assert
 (let ((?x744 ((_ extract 15 0) arg0.image)))
 (let ((?x554 (bvand ?x744 (_ bv255 16))))
 (let (($x634 (= arg1 (_ bv1 1))))
 (let ((?x46 (ite $x634 ?x554 (ite (not $x634) (bvand ((_ extract 31 16) arg0.image) (_ bv255 16)) (_ bv0 16)))))
 (= src.value ?x46))))))
(assert
 (= src.invalid (or (= src.class (_ bv3 2)))))
(assert
 (let (($x634 (= arg1 (_ bv1 1))))
 (let ((?x520 (ite $x634 (_ bv0 2) (ite (not $x634) (_ bv0 2) (_ bv3 2)))))
 (= dst.class ?x520))))
(assert
 (let ((?x744 ((_ extract 15 0) arg0.image)))
 (let ((?x554 (bvand ?x744 (_ bv255 16))))
 (let (($x634 (= arg1 (_ bv1 1))))
 (let ((?x46 (ite $x634 ?x554 (ite (not $x634) (bvand ((_ extract 31 16) arg0.image) (_ bv255 16)) (_ bv0 16)))))
 (= dst.value ?x46))))))
(assert
 (let (($x634 (= arg1 (_ bv1 1))))
 (let (($x524 (and $x634 false)))
 (let (($x80 (and $x634 (and (distinct (bvand (bvadd arg0.base (_ bv0 64)) (_ bv0 64)) (_ bv0 64)) true))))
 (let (($x390 (not $x634)))
 (let (($x474 (and $x390 false)))
 (let (($x376 (and $x390 (and (distinct (bvand (bvadd arg0.base (_ bv2 64)) (_ bv0 64)) (_ bv0 64)) true))))
 (let (($x688 (= dst.class (_ bv3 2))))
 (let (($x659 (or $x688 $x474 $x376 $x474 $x474 $x474 $x474 $x524 $x80 $x524 $x524 $x524 $x524)))
 (= dst.invalid $x659))))))))))
(assert
 (let (($x663 (= dst.class (_ bv0 2))))
(let (($x306 (= src.class (_ bv0 2))))
(or src.invalid dst.invalid (and (distinct src.class dst.class) true) (and $x306 $x663 (and (distinct src.value dst.value) true))))))
(check-sat)
