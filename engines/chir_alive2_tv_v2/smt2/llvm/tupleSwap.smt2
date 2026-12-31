; Wave 31 llvm @_CN4wave9tupleSwapHT1_llEb tupleSwap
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
 (let ((?x102 (ite $x698 (_ bv0 2) (ite (not $x698) (_ bv0 2) (_ bv3 2)))))
 (= src.class ?x102))))
(assert
 (let ((?x558 ((_ extract 127 64) arg0.image)))
 (let ((?x898 ((_ extract 63 0) arg0.image)))
 (let ((?x549 (bvsub ?x898 ?x558)))
 (let (($x698 (= arg1 (_ bv1 1))))
 (let (($x174 (not $x698)))
 (let ((?x829 (bvsub ?x558 ?x898)))
 (let ((?x182 (ite $x698 ?x829 (ite $x174 ?x549 (_ bv0 64)))))
 (= src.value ?x182)))))))))
(assert
 (= src.invalid (or (= src.class (_ bv3 2)))))
(assert
 (let (($x698 (= arg1 (_ bv1 1))))
 (let ((?x102 (ite $x698 (_ bv0 2) (ite (not $x698) (_ bv0 2) (_ bv3 2)))))
 (= dst.class ?x102))))
(assert
 (let ((?x558 ((_ extract 127 64) arg0.image)))
 (let ((?x898 ((_ extract 63 0) arg0.image)))
 (let ((?x549 (bvsub ?x898 ?x558)))
 (let (($x698 (= arg1 (_ bv1 1))))
 (let (($x174 (not $x698)))
 (let ((?x829 (bvsub ?x558 ?x898)))
 (let ((?x182 (ite $x698 ?x829 (ite $x174 ?x549 (_ bv0 64)))))
 (= dst.value ?x182)))))))))
(assert
 (let (($x698 (= arg1 (_ bv1 1))))
 (let (($x566 (and $x698 false)))
 (let (($x315 (and (distinct (bvand (bvadd arg0.base (_ bv0 64)) (_ bv0 64)) (_ bv0 64)) true)))
 (let (($x305 (and $x698 $x315)))
 (let (($x330 (and (distinct (bvand (bvadd arg0.base (_ bv8 64)) (_ bv0 64)) (_ bv0 64)) true)))
 (let (($x492 (and $x698 $x330)))
 (let (($x174 (not $x698)))
 (let (($x699 (and $x174 false)))
 (let (($x861 (and $x174 $x330)))
 (let (($x248 (and $x174 $x315)))
 (let (($x567 (= dst.class (_ bv3 2))))
 (let (($x559 (or $x567 $x699 $x248 $x699 $x861 $x699 $x699 $x699 $x699 $x566 $x492 $x566 $x305 $x566 $x566 $x566 $x566)))
 (= dst.invalid $x559))))))))))))))
(assert
 (let (($x767 (= dst.class (_ bv0 2))))
(let (($x862 (= src.class (_ bv0 2))))
(or src.invalid dst.invalid (and (distinct src.class dst.class) true) (and $x862 $x767 (and (distinct src.value dst.value) true))))))
(check-sat)
