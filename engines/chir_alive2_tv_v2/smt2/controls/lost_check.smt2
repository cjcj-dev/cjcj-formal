; CHIR translation chir @_CN6corpus10checkedMixHaa lost_check
; class 0 return, 1 arithmetic, 2 overflow, 3 incomplete
(set-logic QF_BV)
; benchmark generated from python API
(set-info :status unknown)
(declare-fun arg0 () (_ BitVec 8))
(declare-fun src.class () (_ BitVec 2))
(declare-fun arg1 () (_ BitVec 8))
(declare-fun src.value () (_ BitVec 8))
(declare-fun src.invalid () Bool)
(declare-fun dst.class () (_ BitVec 2))
(declare-fun dst.value () (_ BitVec 8))
(declare-fun dst.invalid () Bool)
(assert
 (let (($x554 (and (distinct (bvadd ((_ sign_extend 8) arg0) ((_ sign_extend 8) (_ bv1 8))) ((_ sign_extend 8) (bvadd arg0 (_ bv1 8)))) true)))
 (let (($x555 (and true $x554)))
 (let (($x531 (and true (not $x554))))
 (let ((?x501 (ite $x531 (_ bv0 2) (ite $x555 (_ bv2 2) (_ bv3 2)))))
 (= src.class ?x501))))))
(assert
 (let ((?x519 (bvadd arg0 (_ bv1 8))))
 (let ((?x627 (bvxor ?x519 arg1)))
 (let (($x554 (and (distinct (bvadd ((_ sign_extend 8) arg0) ((_ sign_extend 8) (_ bv1 8))) ((_ sign_extend 8) ?x519)) true)))
 (let (($x531 (and true (not $x554))))
 (let ((?x633 (ite $x531 ?x627 (_ bv0 8))))
 (= src.value ?x633)))))))
(assert
 (= src.invalid (or (= src.class (_ bv3 2)))))
(assert
 (let ((?x532 (ite true (_ bv0 2) (_ bv3 2))))
 (= dst.class ?x532)))
(assert
 (let ((?x519 (bvadd arg0 (_ bv1 8))))
 (let ((?x627 (bvxor ?x519 arg1)))
 (let ((?x504 (ite true ?x627 (_ bv0 8))))
 (= dst.value ?x504)))))
(assert
 (= dst.invalid (or (= dst.class (_ bv3 2)))))
(assert
 (let (($x522 (= dst.class (_ bv0 2))))
 (let (($x499 (= src.class (_ bv0 2))))
 (or src.invalid dst.invalid (and (distinct src.class dst.class) true) (and $x499 $x522 (and (distinct src.value dst.value) true))))))
(assert
 (not src.invalid))
(assert
 (and (distinct dst.class (_ bv3 2)) true))
(check-sat)
(get-model)
