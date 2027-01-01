; CHIR translation llvm @_CN6corpus10checkedMixHaa checkedMix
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
 (let ((?x509 (ite $x531 (_ bv0 2) (ite $x555 (_ bv2 2) (_ bv3 2)))))
 (= src.class ?x509))))))
(assert
 (let ((?x519 (bvadd arg0 (_ bv1 8))))
 (let ((?x627 (bvxor ?x519 arg1)))
 (let (($x554 (and (distinct (bvadd ((_ sign_extend 8) arg0) ((_ sign_extend 8) (_ bv1 8))) ((_ sign_extend 8) ?x519)) true)))
 (let (($x531 (and true (not $x554))))
 (let ((?x471 (ite $x531 ?x627 (_ bv0 8))))
 (= src.value ?x471)))))))
(assert
 (= src.invalid (or (= src.class (_ bv3 2)))))
(assert
 (let (($x523 (or (bvsle arg0 (_ bv0 8)) (not (bvsle (bvadd (_ bv1 8) arg0) (_ bv0 8))))))
 (let ((?x478 (ite $x523 (_ bv0 2) (_ bv3 2))))
 (let (($x533 (not $x523)))
 (let ((?x537 (ite $x533 (_ bv2 2) ?x478)))
 (= dst.class ?x537))))))
(assert
 (let ((?x519 (bvadd arg0 (_ bv1 8))))
 (let ((?x627 (bvxor ?x519 arg1)))
 (let (($x523 (or (bvsle arg0 (_ bv0 8)) (not (bvsle (bvadd (_ bv1 8) arg0) (_ bv0 8))))))
 (let ((?x549 (ite $x523 ?x627 (_ bv0 8))))
 (= dst.value ?x549))))))
(assert
 (let (($x523 (or (bvsle arg0 (_ bv0 8)) (not (bvsle (bvadd (_ bv1 8) arg0) (_ bv0 8))))))
 (let (($x518 (and $x523 false)))
 (let (($x646 (= dst.class (_ bv3 2))))
 (= dst.invalid (or $x646 $x518 $x518))))))
(assert
 (let (($x501 (= dst.class (_ bv0 2))))
(let (($x503 (= src.class (_ bv0 2))))
(or src.invalid dst.invalid (and (distinct src.class dst.class) true) (and $x503 $x501 (and (distinct src.value dst.value) true))))))
(check-sat)
