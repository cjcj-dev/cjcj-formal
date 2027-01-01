; CHIR translation chir @_CN6corpus8tryRightHta tryRight
; class 0 return, 1 arithmetic, 2 overflow, 3 incomplete
(set-logic QF_BV)
; benchmark generated from python API
(set-info :status unknown)
(declare-fun arg1 () (_ BitVec 8))
(declare-fun src.class () (_ BitVec 2))
(declare-fun arg0 () (_ BitVec 16))
(declare-fun src.value () (_ BitVec 16))
(declare-fun src.invalid () Bool)
(declare-fun dst.class () (_ BitVec 2))
(declare-fun dst.value () (_ BitVec 16))
(declare-fun dst.invalid () Bool)
(assert
 (let (($x303 (or (not (= ((_ extract 7 5) arg1) (_ bv0 3))) (bvule (_ bv16 5) ((_ extract 4 0) arg1)))))
 (let (($x439 (not $x303)))
 (let ((?x137 (ite $x303 (_ bv0 2) (ite $x439 (_ bv0 2) (_ bv3 2)))))
 (= src.class ?x137)))))
(assert
 (let ((?x643 (bvand (bvlshr arg0 ((_ zero_extend 8) arg1)) (_ bv255 16))))
 (let (($x303 (or (not (= ((_ extract 7 5) arg1) (_ bv0 3))) (bvule (_ bv16 5) ((_ extract 4 0) arg1)))))
 (let (($x439 (not $x303)))
 (let ((?x184 (bvand (bvadd arg0 (_ bv1 16)) (_ bv255 16))))
 (let ((?x352 (ite $x303 ?x184 (ite $x439 ?x643 (_ bv0 16)))))
 (= src.value ?x352)))))))
(assert
 (= src.invalid (or (= src.class (_ bv3 2)))))
(assert
 (let (($x303 (or (not (= ((_ extract 7 5) arg1) (_ bv0 3))) (bvule (_ bv16 5) ((_ extract 4 0) arg1)))))
 (let (($x439 (not $x303)))
 (let ((?x137 (ite $x303 (_ bv0 2) (ite $x439 (_ bv0 2) (_ bv3 2)))))
 (= dst.class ?x137)))))
(assert
 (let ((?x643 (bvand (bvlshr arg0 ((_ zero_extend 8) arg1)) (_ bv255 16))))
 (let (($x303 (or (not (= ((_ extract 7 5) arg1) (_ bv0 3))) (bvule (_ bv16 5) ((_ extract 4 0) arg1)))))
 (let (($x439 (not $x303)))
 (let ((?x184 (bvand (bvadd arg0 (_ bv1 16)) (_ bv255 16))))
 (let ((?x352 (ite $x303 ?x184 (ite $x439 ?x643 (_ bv0 16)))))
 (= dst.value ?x352)))))))
(assert
 (= dst.invalid (or (= dst.class (_ bv3 2)))))
(assert
 (let (($x733 (= dst.class (_ bv0 2))))
(let (($x170 (= src.class (_ bv0 2))))
(or src.invalid dst.invalid (and (distinct src.class dst.class) true) (and $x170 $x733 (and (distinct src.value dst.value) true))))))
(check-sat)
