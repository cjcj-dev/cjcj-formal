; CHIR translation llvm @_CN6corpus7duoMaskHRNY_3DuoItEb generic_field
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
 (let ((?x599 (ite $x634 (_ bv0 2) (ite (not $x634) (_ bv0 2) (_ bv3 2)))))
 (= src.class ?x599))))
(assert
 (let ((?x744 ((_ extract 15 0) arg0.image)))
 (let ((?x554 (bvand ?x744 (_ bv255 16))))
 (let (($x634 (= arg1 (_ bv1 1))))
 (let ((?x10 (ite $x634 ?x554 (ite (not $x634) (bvand ((_ extract 31 16) arg0.image) (_ bv255 16)) (_ bv0 16)))))
 (= src.value ?x10))))))
(assert
 (= src.invalid (or (= src.class (_ bv3 2)))))
(assert
 (let (($x634 (= arg1 (_ bv1 1))))
 (let ((?x599 (ite $x634 (_ bv0 2) (ite (not $x634) (_ bv0 2) (_ bv3 2)))))
 (= dst.class ?x599))))
(assert
 (let ((?x744 ((_ extract 15 0) arg0.image)))
 (let ((?x554 (bvand ?x744 (_ bv255 16))))
 (let (($x634 (= arg1 (_ bv1 1))))
 (let ((?x506 (ite $x634 ?x554 (ite (not $x634) ?x554 (_ bv0 16)))))
 (= dst.value ?x506))))))
(assert
 (let (($x634 (= arg1 (_ bv1 1))))
 (let (($x524 (and $x634 false)))
 (let (($x680 (and (distinct (bvand (bvadd arg0.base (_ bv0 64)) (_ bv0 64)) (_ bv0 64)) true)))
 (let (($x80 (and $x634 $x680)))
 (let (($x390 (not $x634)))
 (let (($x474 (and $x390 false)))
 (let (($x686 (and $x390 $x680)))
 (let (($x519 (= dst.class (_ bv3 2))))
 (let (($x333 (or $x519 $x474 $x686 $x474 $x474 $x474 $x474 $x524 $x80 $x524 $x524 $x524 $x524)))
 (= dst.invalid $x333)))))))))))
(assert
 (let (($x746 (= dst.class (_ bv0 2))))
 (let (($x467 (= src.class (_ bv0 2))))
 (or src.invalid dst.invalid (and (distinct src.class dst.class) true) (and $x467 $x746 (and (distinct src.value dst.value) true))))))
(assert
 (not src.invalid))
(assert
 (and (distinct dst.class (_ bv3 2)) true))
(check-sat)
(get-model)
