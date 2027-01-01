; CHIR translation llvm @_CN6corpus9rightMaskHms rightMask
; class 0 return, 1 arithmetic, 2 overflow, 3 incomplete
(set-logic QF_BV)
; benchmark generated from python API
(set-info :status unknown)
(declare-fun arg1 () (_ BitVec 16))
(declare-fun src.class () (_ BitVec 2))
(declare-fun arg0 () (_ BitVec 64))
(declare-fun src.value () (_ BitVec 64))
(declare-fun src.invalid () Bool)
(declare-fun dst.class () (_ BitVec 2))
(declare-fun dst.value () (_ BitVec 64))
(declare-fun dst.invalid () Bool)
(assert
 (let (($x680 (and true (not (bvuge arg1 (_ bv64 16))))))
 (let ((?x499 (ite $x680 (_ bv0 2) (ite (and true (bvuge arg1 (_ bv64 16))) (_ bv1 2) (_ bv3 2)))))
 (= src.class ?x499))))
(assert
 (let ((?x674 (bvand (bvlshr arg0 ((_ zero_extend 48) arg1)) (_ bv65535 64))))
 (let (($x680 (and true (not (bvuge arg1 (_ bv64 16))))))
 (let ((?x383 (ite $x680 ?x674 (_ bv0 64))))
 (= src.value ?x383)))))
(assert
 (= src.invalid (or (= src.class (_ bv3 2)))))
(assert
 (let (($x659 (or (not (= ((_ extract 15 7) arg1) (_ bv0 9))) (bvule (_ bv64 7) ((_ extract 6 0) arg1)))))
 (let (($x661 (not $x659)))
 (let (($x313 (bvsle (_ bv0 16) arg1)))
 (let (($x753 (and $x659 $x313)))
 (let (($x524 (and $x659 (not $x313))))
 (let ((?x625 (ite $x524 (_ bv1 2) (ite $x753 (_ bv1 2) (ite $x661 (_ bv0 2) (_ bv3 2))))))
 (= dst.class ?x625))))))))
(assert
 (let ((?x674 (bvand (bvlshr arg0 ((_ zero_extend 48) arg1)) (_ bv65535 64))))
 (let (($x659 (or (not (= ((_ extract 15 7) arg1) (_ bv0 9))) (bvule (_ bv64 7) ((_ extract 6 0) arg1)))))
 (let (($x661 (not $x659)))
 (let ((?x523 (ite $x661 ?x674 (_ bv0 64))))
 (= dst.value ?x523))))))
(assert
 (let (($x659 (or (not (= ((_ extract 15 7) arg1) (_ bv0 9))) (bvule (_ bv64 7) ((_ extract 6 0) arg1)))))
 (let (($x661 (not $x659)))
 (let (($x657 (and $x661 false)))
 (let (($x727 (and $x661 (bvuge ((_ zero_extend 48) arg1) (_ bv64 64)))))
 (let (($x599 (= dst.class (_ bv3 2))))
 (= dst.invalid (or $x599 $x727 $x657 $x657))))))))
(assert
 (let (($x436 (= dst.class (_ bv0 2))))
(let (($x9 (= src.class (_ bv0 2))))
(or src.invalid dst.invalid (and (distinct src.class dst.class) true) (and $x9 $x436 (and (distinct src.value dst.value) true))))))
(check-sat)
