; Wave 32 wasm32-js llvm @_CN4wave12unsignedHighHmm unsigned_shift
; class 0 return, 1 arithmetic, 2 overflow, 3 incomplete
(set-logic QF_UFBV)
; benchmark generated from python API
(set-info :status unknown)
(declare-fun arg1 () (_ BitVec 64))
(declare-fun src.class () (_ BitVec 2))
(declare-fun arg0 () (_ BitVec 64))
(declare-fun src.value () (_ BitVec 64))
(declare-fun src.invalid () Bool)
(declare-fun dst.class () (_ BitVec 2))
(declare-fun dst.value () (_ BitVec 64))
(declare-fun dst.invalid () Bool)
(assert
 (let (($x623 (and true (not (bvuge arg1 (_ bv64 64))))))
 (let ((?x195 (ite $x623 (_ bv0 2) (ite (and true (bvuge arg1 (_ bv64 64))) (_ bv1 2) (_ bv3 2)))))
 (= src.class ?x195))))
(assert
 (let ((?x1021 (bvlshr arg0 arg1)))
 (let (($x623 (and true (not (bvuge arg1 (_ bv64 64))))))
 (let ((?x737 (ite $x623 ?x1021 (_ bv0 64))))
 (= src.value ?x737)))))
(assert
 (= src.invalid (or (= src.class (_ bv3 2)))))
(assert
 (let (($x962 (or (not (= ((_ extract 63 7) arg1) (_ bv0 57))) (bvule (_ bv64 7) ((_ extract 6 0) arg1)))))
 (let (($x1922 (not $x962)))
 (let (($x484 (bvsle (_ bv0 64) arg1)))
 (let (($x589 (and $x962 $x484)))
 (let (($x681 (and $x962 (not $x484))))
 (let ((?x1069 (ite $x681 (_ bv1 2) (ite $x589 (_ bv1 2) (ite $x1922 (_ bv0 2) (_ bv3 2))))))
 (= dst.class ?x1069))))))))
(assert
 (let ((?x1169 (bvashr arg0 arg1)))
 (let (($x962 (or (not (= ((_ extract 63 7) arg1) (_ bv0 57))) (bvule (_ bv64 7) ((_ extract 6 0) arg1)))))
 (let (($x1922 (not $x962)))
 (let ((?x1655 (ite $x1922 ?x1169 (_ bv0 64))))
 (= dst.value ?x1655))))))
(assert
 (let (($x962 (or (not (= ((_ extract 63 7) arg1) (_ bv0 57))) (bvule (_ bv64 7) ((_ extract 6 0) arg1)))))
 (let (($x1922 (not $x962)))
 (let (($x745 (and $x1922 false)))
 (let (($x999 (bvuge arg1 (_ bv64 64))))
 (let (($x77 (and $x1922 $x999)))
 (let (($x554 (= dst.class (_ bv3 2))))
 (= dst.invalid (or $x554 $x77 $x745 $x745 $x745 $x745)))))))))
(assert
 (let (($x1056 (= dst.class (_ bv0 2))))
 (let (($x756 (= src.class (_ bv0 2))))
 (or src.invalid dst.invalid (and (distinct src.class dst.class) true) (and $x756 $x1056 (and (distinct src.value dst.value) true))))))
(assert
 (not src.invalid))
(assert
 (and (distinct dst.class (_ bv3 2)) true))
(check-sat)
(get-model)
