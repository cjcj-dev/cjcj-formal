; Wave 32 wasm32-js llvm @_CN4wave10signedHighHli signed_shift
; class 0 return, 1 arithmetic, 2 overflow, 3 incomplete
(set-logic QF_UFBV)
; benchmark generated from python API
(set-info :status unknown)
(declare-fun arg1 () (_ BitVec 32))
(declare-fun src.class () (_ BitVec 2))
(declare-fun arg0 () (_ BitVec 64))
(declare-fun src.value () (_ BitVec 64))
(declare-fun src.invalid () Bool)
(declare-fun dst.class () (_ BitVec 2))
(declare-fun dst.value () (_ BitVec 64))
(declare-fun dst.invalid () Bool)
(assert
 (let (($x1098 (and true (not (bvuge arg1 (_ bv64 32))))))
 (let ((?x854 (ite $x1098 (_ bv0 2) (ite (and true (bvuge arg1 (_ bv64 32))) (_ bv1 2) (_ bv3 2)))))
 (= src.class ?x854))))
(assert
 (let ((?x1103 (bvashr arg0 ((_ zero_extend 32) arg1))))
 (let (($x1098 (and true (not (bvuge arg1 (_ bv64 32))))))
 (let ((?x768 (ite $x1098 ?x1103 (_ bv0 64))))
 (= src.value ?x768)))))
(assert
 (= src.invalid (or (= src.class (_ bv3 2)))))
(assert
 (let ((?x993 ((_ extract 6 0) arg1)))
 (let (($x415 (bvule (_ bv64 7) ?x993)))
 (let (($x709 (or (not (= ((_ extract 31 7) arg1) (_ bv0 25))) $x415)))
 (let (($x1101 (not $x709)))
 (let (($x1219 (bvsle (_ bv0 32) arg1)))
 (let (($x1252 (and $x709 $x1219)))
 (let (($x838 (and $x709 (not $x1219))))
 (let ((?x1071 (ite $x838 (_ bv1 2) (ite $x1252 (_ bv1 2) (ite $x1101 (_ bv0 2) (_ bv3 2))))))
 (= dst.class ?x1071))))))))))
(assert
 (let ((?x533 ((_ sign_extend 32) arg1)))
 (let ((?x1062 (bvlshr arg0 ?x533)))
 (let ((?x993 ((_ extract 6 0) arg1)))
 (let (($x415 (bvule (_ bv64 7) ?x993)))
 (let (($x709 (or (not (= ((_ extract 31 7) arg1) (_ bv0 25))) $x415)))
 (let (($x1101 (not $x709)))
 (let ((?x798 (ite $x1101 ?x1062 (_ bv0 64))))
 (= dst.value ?x798)))))))))
(assert
 (let ((?x993 ((_ extract 6 0) arg1)))
 (let (($x415 (bvule (_ bv64 7) ?x993)))
 (let (($x709 (or (not (= ((_ extract 31 7) arg1) (_ bv0 25))) $x415)))
 (let (($x1101 (not $x709)))
 (let (($x503 (and $x1101 false)))
 (let (($x725 (and $x1101 (bvuge ((_ sign_extend 32) arg1) (_ bv64 64)))))
 (let (($x541 (= dst.class (_ bv3 2))))
 (= dst.invalid (or $x541 $x725 $x503 $x503 $x503 $x503))))))))))
(assert
 (let (($x1428 (= dst.class (_ bv0 2))))
 (let (($x49 (= src.class (_ bv0 2))))
 (or src.invalid dst.invalid (and (distinct src.class dst.class) true) (and $x49 $x1428 (and (distinct src.value dst.value) true))))))
(assert
 (not src.invalid))
(assert
 (and (distinct dst.class (_ bv3 2)) true))
(check-sat)
(get-model)
