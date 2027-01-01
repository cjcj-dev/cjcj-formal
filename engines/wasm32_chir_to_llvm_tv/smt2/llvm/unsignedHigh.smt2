; Wasm translation wasm32-js llvm @_CN6corpus12unsignedHighHmm unsignedHigh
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
 (let (($x908 (and true (not (bvuge arg1 (_ bv64 64))))))
 (let ((?x838 (ite $x908 (_ bv0 2) (ite (and true (bvuge arg1 (_ bv64 64))) (_ bv1 2) (_ bv3 2)))))
 (= src.class ?x838))))
(assert
 (let ((?x1041 (bvlshr arg0 arg1)))
 (let (($x908 (and true (not (bvuge arg1 (_ bv64 64))))))
 (let ((?x385 (ite $x908 ?x1041 (_ bv0 64))))
 (= src.value ?x385)))))
(assert
 (= src.invalid (or (= src.class (_ bv3 2)))))
(assert
 (let (($x507 (or (not (= ((_ extract 63 7) arg1) (_ bv0 57))) (bvule (_ bv64 7) ((_ extract 6 0) arg1)))))
 (let (($x804 (not $x507)))
 (let (($x484 (bvsle (_ bv0 64) arg1)))
 (let (($x589 (and $x507 $x484)))
 (let (($x681 (and $x507 (not $x484))))
 (let ((?x996 (ite $x681 (_ bv1 2) (ite $x589 (_ bv1 2) (ite $x804 (_ bv0 2) (_ bv3 2))))))
 (= dst.class ?x996))))))))
(assert
 (let ((?x1041 (bvlshr arg0 arg1)))
 (let (($x507 (or (not (= ((_ extract 63 7) arg1) (_ bv0 57))) (bvule (_ bv64 7) ((_ extract 6 0) arg1)))))
 (let (($x804 (not $x507)))
 (let ((?x152 (ite $x804 ?x1041 (_ bv0 64))))
 (= dst.value ?x152))))))
(assert
 (let (($x507 (or (not (= ((_ extract 63 7) arg1) (_ bv0 57))) (bvule (_ bv64 7) ((_ extract 6 0) arg1)))))
 (let (($x804 (not $x507)))
 (let (($x1182 (and $x804 false)))
 (let (($x939 (bvuge arg1 (_ bv64 64))))
 (let (($x619 (and $x804 $x939)))
 (let (($x624 (= dst.class (_ bv3 2))))
 (= dst.invalid (or $x624 $x619 $x1182 $x1182 $x1182 $x1182)))))))))
(assert
 (let (($x207 (= dst.class (_ bv0 2))))
(let (($x609 (= src.class (_ bv0 2))))
(or src.invalid dst.invalid (and (distinct src.class dst.class) true) (and $x609 $x207 (and (distinct src.value dst.value) true))))))
(check-sat)
