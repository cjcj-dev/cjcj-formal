; Wasm translation wasm32-js llvm @_CN6corpus9wordIndexHqi native_guard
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
 (let ((?x1530 (ite $x1714 (_ bv0 2) (ite (and true (bvuge arg1 (_ bv32 32))) (_ bv1 2) (_ bv3 2)))))
 (= src.class ?x1530))))
(assert
 (let ((?x687 (bvashr arg0 arg1)))
 (let (($x1714 (and true (not (bvuge arg1 (_ bv32 32))))))
 (let ((?x1061 (ite $x1714 ?x687 (_ bv0 32))))
 (= src.value ?x1061)))))
(assert
 (= src.invalid (or (= src.class (_ bv3 2)))))
(assert
 (let (($x1584 (or (not (= ((_ extract 31 7) arg1) (_ bv0 25))) (bvule (_ bv64 7) ((_ extract 6 0) arg1)))))
 (let (($x1037 (not $x1584)))
 (let (($x759 (bvsle (_ bv0 32) arg1)))
 (let (($x613 (and $x1584 $x759)))
 (let (($x962 (not $x759)))
 (let (($x1291 (and $x1584 $x962)))
 (let ((?x1059 (ite $x1291 (_ bv1 2) (ite $x613 (_ bv1 2) (ite $x1037 (_ bv0 2) (_ bv3 2))))))
 (= dst.class ?x1059)))))))))
(assert
 (let ((?x687 (bvashr arg0 arg1)))
 (let (($x1584 (or (not (= ((_ extract 31 7) arg1) (_ bv0 25))) (bvule (_ bv64 7) ((_ extract 6 0) arg1)))))
 (let (($x1037 (not $x1584)))
 (let ((?x988 (ite $x1037 ?x687 (_ bv0 32))))
 (= dst.value ?x988))))))
(assert
 (let (($x1584 (or (not (= ((_ extract 31 7) arg1) (_ bv0 25))) (bvule (_ bv64 7) ((_ extract 6 0) arg1)))))
 (let (($x1037 (not $x1584)))
 (let (($x507 (and $x1037 false)))
 (let (($x619 (bvuge arg1 (_ bv32 32))))
 (let (($x139 (and $x1037 $x619)))
 (let (($x425 (= dst.class (_ bv3 2))))
 (= dst.invalid (or $x425 $x139 $x507 $x507 $x507 $x507)))))))))
(assert
 (let (($x476 (= dst.class (_ bv0 2))))
 (let (($x543 (= src.class (_ bv0 2))))
 (or src.invalid dst.invalid (and (distinct src.class dst.class) true) (and $x543 $x476 (and (distinct src.value dst.value) true))))))
(assert
 (not src.invalid))
(assert
 (and (distinct dst.class (_ bv3 2)) true))
(check-sat)
(get-model)
