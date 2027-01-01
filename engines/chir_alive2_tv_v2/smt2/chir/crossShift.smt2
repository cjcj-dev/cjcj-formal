; CHIR translation chir @_CN6corpus10crossShiftHjji crossShift
; class 0 return, 1 arithmetic, 2 overflow, 3 incomplete
(set-logic QF_BV)
; benchmark generated from python API
(set-info :status unknown)
(declare-fun arg2 () (_ BitVec 32))
(declare-fun src.class () (_ BitVec 2))
(declare-fun arg1 () (_ BitVec 32))
(declare-fun arg0 () (_ BitVec 32))
(declare-fun src.value () (_ BitVec 32))
(declare-fun src.invalid () Bool)
(declare-fun dst.class () (_ BitVec 2))
(declare-fun dst.value () (_ BitVec 32))
(declare-fun dst.invalid () Bool)
(assert
 (let ((?x315 (bvsub (_ bv32 32) arg2)))
 (let (($x27 (bvuge ?x315 (_ bv32 32))))
 (let (($x55 (and true (not (bvuge arg2 (_ bv32 32))))))
 (let (($x376 (and $x55 $x27)))
 (let (($x536 (and $x55 (not $x27))))
 (let ((?x369 (ite $x536 (_ bv0 2) (ite $x376 (_ bv1 2) (ite (and true (bvuge arg2 (_ bv32 32))) (_ bv1 2) (_ bv3 2))))))
 (= src.class ?x369))))))))
(assert
 (let ((?x22 (bvshl arg0 arg2)))
 (let ((?x460 (bvor ?x22 (bvlshr arg1 (bvsub (_ bv32 32) arg2)))))
 (let (($x55 (and true (not (bvuge arg2 (_ bv32 32))))))
 (let (($x536 (and $x55 (not (bvuge (bvsub (_ bv32 32) arg2) (_ bv32 32))))))
 (let ((?x440 (ite $x536 ?x460 (_ bv0 32))))
 (= src.value ?x440)))))))
(assert
 (= src.invalid (or (= src.class (_ bv3 2)))))
(assert
 (let ((?x315 (bvsub (_ bv32 32) arg2)))
 (let (($x27 (bvuge ?x315 (_ bv32 32))))
 (let (($x55 (and true (not (bvuge arg2 (_ bv32 32))))))
 (let (($x376 (and $x55 $x27)))
 (let (($x536 (and $x55 (not $x27))))
 (let ((?x369 (ite $x536 (_ bv0 2) (ite $x376 (_ bv1 2) (ite (and true (bvuge arg2 (_ bv32 32))) (_ bv1 2) (_ bv3 2))))))
 (= dst.class ?x369))))))))
(assert
 (let ((?x22 (bvshl arg0 arg2)))
 (let ((?x460 (bvor ?x22 (bvlshr arg1 (bvsub (_ bv32 32) arg2)))))
 (let (($x55 (and true (not (bvuge arg2 (_ bv32 32))))))
 (let (($x536 (and $x55 (not (bvuge (bvsub (_ bv32 32) arg2) (_ bv32 32))))))
 (let ((?x440 (ite $x536 ?x460 (_ bv0 32))))
 (= dst.value ?x440)))))))
(assert
 (= dst.invalid (or (= dst.class (_ bv3 2)))))
(assert
 (let (($x360 (= dst.class (_ bv0 2))))
(let (($x348 (= src.class (_ bv0 2))))
(or src.invalid dst.invalid (and (distinct src.class dst.class) true) (and $x348 $x360 (and (distinct src.value dst.value) true))))))
(check-sat)
