; CHIR translation chir @_CN6corpus9rightMaskHms rightMask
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
 (let ((?x261 (ite $x680 (_ bv0 2) (ite (and true (bvuge arg1 (_ bv64 16))) (_ bv1 2) (_ bv3 2)))))
 (= src.class ?x261))))
(assert
 (let ((?x674 (bvand (bvlshr arg0 ((_ zero_extend 48) arg1)) (_ bv65535 64))))
 (let (($x680 (and true (not (bvuge arg1 (_ bv64 16))))))
 (let ((?x348 (ite $x680 ?x674 (_ bv0 64))))
 (= src.value ?x348)))))
(assert
 (= src.invalid (or (= src.class (_ bv3 2)))))
(assert
 (let (($x680 (and true (not (bvuge arg1 (_ bv64 16))))))
 (let ((?x261 (ite $x680 (_ bv0 2) (ite (and true (bvuge arg1 (_ bv64 16))) (_ bv1 2) (_ bv3 2)))))
 (= dst.class ?x261))))
(assert
 (let ((?x674 (bvand (bvlshr arg0 ((_ zero_extend 48) arg1)) (_ bv65535 64))))
 (let (($x680 (and true (not (bvuge arg1 (_ bv64 16))))))
 (let ((?x348 (ite $x680 ?x674 (_ bv0 64))))
 (= dst.value ?x348)))))
(assert
 (= dst.invalid (or (= dst.class (_ bv3 2)))))
(assert
 (let (($x499 (= dst.class (_ bv0 2))))
(let (($x678 (= src.class (_ bv0 2))))
(or src.invalid dst.invalid (and (distinct src.class dst.class) true) (and $x678 $x499 (and (distinct src.value dst.value) true))))))
(check-sat)
