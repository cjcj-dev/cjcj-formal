; Wasm translation wasm32-js llvm @_CN6corpus10signedHighHli signed_shift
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
 (let (($x1106 (and true (not (bvuge arg1 (_ bv64 32))))))
 (let ((?x1386 (ite $x1106 (_ bv0 2) (ite (and true (bvuge arg1 (_ bv64 32))) (_ bv1 2) (_ bv3 2)))))
 (= src.class ?x1386))))
(assert
 (let ((?x1104 (bvashr arg0 ((_ zero_extend 32) arg1))))
 (let (($x1106 (and true (not (bvuge arg1 (_ bv64 32))))))
 (let ((?x757 (ite $x1106 ?x1104 (_ bv0 64))))
 (= src.value ?x757)))))
(assert
 (= src.invalid (or (= src.class (_ bv3 2)))))
(assert
 (let ((?x701 ((_ extract 6 0) arg1)))
 (let (($x1219 (bvule (_ bv64 7) ?x701)))
 (let (($x1120 (or (not (= ((_ extract 31 7) arg1) (_ bv0 25))) $x1219)))
 (let (($x503 (not $x1120)))
 (let (($x1098 (bvsle (_ bv0 32) arg1)))
 (let (($x834 (and $x1120 $x1098)))
 (let (($x822 (and $x1120 (not $x1098))))
 (let ((?x1071 (ite $x822 (_ bv1 2) (ite $x834 (_ bv1 2) (ite $x503 (_ bv0 2) (_ bv3 2))))))
 (= dst.class ?x1071))))))))))
(assert
 (let ((?x1103 ((_ sign_extend 32) arg1)))
 (let ((?x1059 (bvlshr arg0 ?x1103)))
 (let ((?x701 ((_ extract 6 0) arg1)))
 (let (($x1219 (bvule (_ bv64 7) ?x701)))
 (let (($x1120 (or (not (= ((_ extract 31 7) arg1) (_ bv0 25))) $x1219)))
 (let (($x503 (not $x1120)))
 (let ((?x773 (ite $x503 ?x1059 (_ bv0 64))))
 (= dst.value ?x773)))))))))
(assert
 (let ((?x701 ((_ extract 6 0) arg1)))
 (let (($x1219 (bvule (_ bv64 7) ?x701)))
 (let (($x1120 (or (not (= ((_ extract 31 7) arg1) (_ bv0 25))) $x1219)))
 (let (($x503 (not $x1120)))
 (let (($x1218 (and $x503 false)))
 (let (($x725 (and $x503 (bvuge ((_ sign_extend 32) arg1) (_ bv64 64)))))
 (let (($x541 (= dst.class (_ bv3 2))))
 (= dst.invalid (or $x541 $x725 $x1218 $x1218 $x1218 $x1218))))))))))
(assert
 (let (($x830 (= dst.class (_ bv0 2))))
 (let (($x786 (= src.class (_ bv0 2))))
 (or src.invalid dst.invalid (and (distinct src.class dst.class) true) (and $x786 $x830 (and (distinct src.value dst.value) true))))))
(assert
 (not src.invalid))
(assert
 (and (distinct dst.class (_ bv3 2)) true))
(check-sat)
(get-model)
