; Wasm translation wasm32-js llvm @_CN6corpus9wordIndexHqi wordIndex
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
 (let (($x1714 (and true (not (bvuge arg1 (_ bv32 32))))))
 (let ((?x1059 (ite $x1714 (_ bv0 2) (ite (and true (bvuge arg1 (_ bv32 32))) (_ bv1 2) (_ bv3 2)))))
 (= src.class ?x1059))))
(assert
 (let ((?x687 (bvashr arg0 arg1)))
 (let (($x1714 (and true (not (bvuge arg1 (_ bv32 32))))))
 (let ((?x400 (ite $x1714 ?x687 (_ bv0 32))))
 (= src.value ?x400)))))
(assert
 (= src.invalid (or (= src.class (_ bv3 2)))))
(assert
 (let (($x605 (or (not (= ((_ extract 31 6) arg1) (_ bv0 26))) (bvule (_ bv32 6) ((_ extract 5 0) arg1)))))
 (let (($x469 (not $x605)))
 (let (($x759 (bvsle (_ bv0 32) arg1)))
 (let (($x718 (and $x605 $x759)))
 (let (($x640 (and $x605 (not $x759))))
 (let ((?x1041 (ite $x640 (_ bv1 2) (ite $x718 (_ bv1 2) (ite $x469 (_ bv0 2) (_ bv3 2))))))
 (= dst.class ?x1041))))))))
(assert
 (let ((?x687 (bvashr arg0 arg1)))
 (let (($x605 (or (not (= ((_ extract 31 6) arg1) (_ bv0 26))) (bvule (_ bv32 6) ((_ extract 5 0) arg1)))))
 (let (($x469 (not $x605)))
 (let ((?x616 (ite $x469 ?x687 (_ bv0 32))))
 (= dst.value ?x616))))))
(assert
 (let (($x605 (or (not (= ((_ extract 31 6) arg1) (_ bv0 26))) (bvule (_ bv32 6) ((_ extract 5 0) arg1)))))
 (let (($x469 (not $x605)))
 (let (($x502 (and $x469 false)))
 (let (($x619 (bvuge arg1 (_ bv32 32))))
 (let (($x1154 (and $x469 $x619)))
 (let (($x1582 (= dst.class (_ bv3 2))))
 (= dst.invalid (or $x1582 $x1154 $x502 $x502 $x502 $x502)))))))))
(assert
 (let (($x1530 (= dst.class (_ bv0 2))))
(let (($x506 (= src.class (_ bv0 2))))
(or src.invalid dst.invalid (and (distinct src.class dst.class) true) (and $x506 $x1530 (and (distinct src.value dst.value) true))))))
(check-sat)
