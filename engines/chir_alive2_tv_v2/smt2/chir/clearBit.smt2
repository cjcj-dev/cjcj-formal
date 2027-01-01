; CHIR translation chir @_CN6corpus8clearBitHml clearBit
; class 0 return, 1 arithmetic, 2 overflow, 3 incomplete
(set-logic QF_BV)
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
 (let (($x552 (and true (not (bvuge arg1 (_ bv64 64))))))
 (let ((?x498 (ite $x552 (_ bv0 2) (ite (and true (bvuge arg1 (_ bv64 64))) (_ bv1 2) (_ bv3 2)))))
 (= src.class ?x498))))
(assert
 (let ((?x530 (bvshl (_ bv1 64) arg1)))
 (let ((?x51 (bvnot ?x530)))
 (let ((?x544 (bvand arg0 ?x51)))
 (let (($x552 (and true (not (bvuge arg1 (_ bv64 64))))))
 (let ((?x13 (ite $x552 ?x544 (_ bv0 64))))
 (= src.value ?x13)))))))
(assert
 (= src.invalid (or (= src.class (_ bv3 2)))))
(assert
 (let (($x552 (and true (not (bvuge arg1 (_ bv64 64))))))
 (let ((?x498 (ite $x552 (_ bv0 2) (ite (and true (bvuge arg1 (_ bv64 64))) (_ bv1 2) (_ bv3 2)))))
 (= dst.class ?x498))))
(assert
 (let ((?x530 (bvshl (_ bv1 64) arg1)))
 (let ((?x51 (bvnot ?x530)))
 (let ((?x544 (bvand arg0 ?x51)))
 (let (($x552 (and true (not (bvuge arg1 (_ bv64 64))))))
 (let ((?x13 (ite $x552 ?x544 (_ bv0 64))))
 (= dst.value ?x13)))))))
(assert
 (= dst.invalid (or (= dst.class (_ bv3 2)))))
(assert
 (let (($x518 (= dst.class (_ bv0 2))))
(let (($x513 (= src.class (_ bv0 2))))
(or src.invalid dst.invalid (and (distinct src.class dst.class) true) (and $x513 $x518 (and (distinct src.value dst.value) true))))))
(check-sat)
