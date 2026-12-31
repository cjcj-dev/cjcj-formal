; Wave 32 wasm32-js llvm @_CN4wave9wordIndexHqi native_guard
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
 (let ((?x1061 (ite $x724 (_ bv0 2) (ite (and true (bvuge arg1 (_ bv32 32))) (_ bv1 2) (_ bv3 2)))))
 (= src.class ?x1061))))
(assert
 (let ((?x687 (bvashr arg0 arg1)))
 (let (($x724 (and true (not (bvuge arg1 (_ bv32 32))))))
 (let ((?x546 (ite $x724 ?x687 (_ bv0 32))))
 (= src.value ?x546)))))
(assert
 (= src.invalid (or (= src.class (_ bv3 2)))))
(assert
 (let (($x797 (or (not (= ((_ extract 31 7) arg1) (_ bv0 25))) (bvule (_ bv64 7) ((_ extract 6 0) arg1)))))
 (let (($x701 (not $x797)))
 (let (($x870 (bvsle (_ bv0 32) arg1)))
 (let (($x296 (and $x797 $x870)))
 (let (($x460 (not $x870)))
 (let (($x834 (and $x797 $x460)))
 (let ((?x501 (ite $x834 (_ bv1 2) (ite $x296 (_ bv1 2) (ite $x701 (_ bv0 2) (_ bv3 2))))))
 (= dst.class ?x501)))))))))
(assert
 (let ((?x687 (bvashr arg0 arg1)))
 (let (($x797 (or (not (= ((_ extract 31 7) arg1) (_ bv0 25))) (bvule (_ bv64 7) ((_ extract 6 0) arg1)))))
 (let (($x701 (not $x797)))
 (let ((?x617 (ite $x701 ?x687 (_ bv0 32))))
 (= dst.value ?x617))))))
(assert
 (let (($x797 (or (not (= ((_ extract 31 7) arg1) (_ bv0 25))) (bvule (_ bv64 7) ((_ extract 6 0) arg1)))))
 (let (($x701 (not $x797)))
 (let (($x962 (and $x701 false)))
 (let (($x77 (bvuge arg1 (_ bv32 32))))
 (let (($x786 (and $x701 $x77)))
 (let (($x425 (= dst.class (_ bv3 2))))
 (= dst.invalid (or $x425 $x786 $x962 $x962 $x962 $x962)))))))))
(assert
 (let (($x476 (= dst.class (_ bv0 2))))
 (let (($x490 (= src.class (_ bv0 2))))
 (or src.invalid dst.invalid (and (distinct src.class dst.class) true) (and $x490 $x476 (and (distinct src.value dst.value) true))))))
(assert
 (not src.invalid))
(assert
 (and (distinct dst.class (_ bv3 2)) true))
(check-sat)
(get-model)
