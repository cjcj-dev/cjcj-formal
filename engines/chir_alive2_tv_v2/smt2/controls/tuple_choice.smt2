; Wave 31 chir @_CN4wave9tupleSwapHT1_llEb tuple_choice
; class 0 return, 1 arithmetic, 2 overflow, 3 incomplete
(set-logic QF_BV)
; benchmark generated from python API
(set-info :status unknown)
(declare-fun arg0.base () (_ BitVec 64))
(declare-fun arg1 () (_ BitVec 1))
(declare-fun src.class () (_ BitVec 2))
(declare-fun arg0.image () (_ BitVec 128))
(declare-fun src.value () (_ BitVec 64))
(declare-fun src.invalid () Bool)
(declare-fun dst.class () (_ BitVec 2))
(declare-fun dst.value () (_ BitVec 64))
(declare-fun dst.invalid () Bool)
(assert
 (and (distinct arg0.base (_ bv0 64)) true))
(assert
 (= (bvand arg0.base (_ bv7 64)) (_ bv0 64)))
(assert
 (bvule arg0.base (_ bv18446744073709551599 64)))
(assert
 (let (($x698 (= arg1 (_ bv1 1))))
 (let ((?x599 (ite $x698 (_ bv0 2) (ite (not $x698) (_ bv0 2) (_ bv3 2)))))
 (= src.class ?x599))))
(assert
 (let ((?x558 ((_ extract 127 64) arg0.image)))
 (let ((?x898 ((_ extract 63 0) arg0.image)))
 (let ((?x549 (bvsub ?x898 ?x558)))
 (let (($x698 (= arg1 (_ bv1 1))))
 (let (($x174 (not $x698)))
 (let ((?x829 (bvsub ?x558 ?x898)))
 (let ((?x761 (ite $x698 ?x829 (ite $x174 ?x549 (_ bv0 64)))))
 (= src.value ?x761)))))))))
(assert
 (= src.invalid (or (= src.class (_ bv3 2)))))
(assert
 (let (($x698 (= arg1 (_ bv1 1))))
 (let ((?x599 (ite $x698 (_ bv0 2) (ite (not $x698) (_ bv0 2) (_ bv3 2)))))
 (= dst.class ?x599))))
(assert
 (let ((?x898 ((_ extract 63 0) arg0.image)))
 (let ((?x558 ((_ extract 127 64) arg0.image)))
 (let ((?x829 (bvsub ?x558 ?x898)))
 (let (($x698 (= arg1 (_ bv1 1))))
 (let (($x174 (not $x698)))
 (let ((?x549 (bvsub ?x898 ?x558)))
 (let ((?x708 (ite $x698 ?x549 (ite $x174 ?x829 (_ bv0 64)))))
 (= dst.value ?x708)))))))))
(assert
 (= dst.invalid (or (= dst.class (_ bv3 2)))))
(assert
 (let (($x697 (= dst.class (_ bv0 2))))
 (let (($x149 (= src.class (_ bv0 2))))
 (or src.invalid dst.invalid (and (distinct src.class dst.class) true) (and $x149 $x697 (and (distinct src.value dst.value) true))))))
(assert
 (not src.invalid))
(assert
 (and (distinct dst.class (_ bv3 2)) true))
(check-sat)
(get-model)
