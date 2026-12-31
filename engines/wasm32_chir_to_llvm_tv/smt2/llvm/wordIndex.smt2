; Wave 32 wasm32-js llvm @_CN4wave9wordIndexHqi wordIndex
; class 0 return, 1 arithmetic, 2 overflow, 3 incomplete
(set-logic QF_UFBV)
; benchmark generated from python API
(set-info :status unknown)
(declare-fun arg1 () (_ BitVec 32))
(declare-fun src.class () (_ BitVec 2))
(declare-fun arg0 () (_ BitVec 32))
(declare-fun src.value () (_ BitVec 32))
(declare-fun src.invalid () Bool)
(declare-fun dst.class () (_ BitVec 2))
(declare-fun dst.value () (_ BitVec 32))
(declare-fun dst.invalid () Bool)
(assert
 (let (($x724 (and true (not (bvuge arg1 (_ bv32 32))))))
 (let ((?x501 (ite $x724 (_ bv0 2) (ite (and true (bvuge arg1 (_ bv32 32))) (_ bv1 2) (_ bv3 2)))))
 (= src.class ?x501))))
(assert
 (let ((?x687 (bvashr arg0 arg1)))
 (let (($x724 (and true (not (bvuge arg1 (_ bv32 32))))))
 (let ((?x1045 (ite $x724 ?x687 (_ bv0 32))))
 (= src.value ?x1045)))))
(assert
 (= src.invalid (or (= src.class (_ bv3 2)))))
(assert
 (let (($x544 (or (not (= ((_ extract 31 6) arg1) (_ bv0 26))) (bvule (_ bv32 6) ((_ extract 5 0) arg1)))))
 (let (($x502 (not $x544)))
 (let (($x870 (bvsle (_ bv0 32) arg1)))
 (let (($x373 (and $x544 $x870)))
 (let (($x640 (and $x544 (not $x870))))
 (let ((?x757 (ite $x640 (_ bv1 2) (ite $x373 (_ bv1 2) (ite $x502 (_ bv0 2) (_ bv3 2))))))
 (= dst.class ?x757))))))))
(assert
 (let ((?x687 (bvashr arg0 arg1)))
 (let (($x544 (or (not (= ((_ extract 31 6) arg1) (_ bv0 26))) (bvule (_ bv32 6) ((_ extract 5 0) arg1)))))
 (let (($x502 (not $x544)))
 (let ((?x1125 (ite $x502 ?x687 (_ bv0 32))))
 (= dst.value ?x1125))))))
(assert
 (let (($x544 (or (not (= ((_ extract 31 6) arg1) (_ bv0 26))) (bvule (_ bv32 6) ((_ extract 5 0) arg1)))))
 (let (($x502 (not $x544)))
 (let (($x641 (and $x502 false)))
 (let (($x77 (bvuge arg1 (_ bv32 32))))
 (let (($x929 (and $x502 $x77)))
 (let (($x1582 (= dst.class (_ bv3 2))))
 (= dst.invalid (or $x1582 $x929 $x641 $x641 $x641 $x641)))))))))
(assert
 (let (($x1061 (= dst.class (_ bv0 2))))
(let (($x591 (= src.class (_ bv0 2))))
(or src.invalid dst.invalid (and (distinct src.class dst.class) true) (and $x591 $x1061 (and (distinct src.value dst.value) true))))))
(check-sat)
