; CHIR translation chir @_CN6corpus7divMaskHtt divMask
; class 0 return, 1 arithmetic, 2 overflow, 3 incomplete
(set-logic QF_BV)
; benchmark generated from python API
(set-info :status unknown)
(declare-fun arg1 () (_ BitVec 16))
(declare-fun src.class () (_ BitVec 2))
(declare-fun arg0 () (_ BitVec 16))
(declare-fun src.value () (_ BitVec 16))
(declare-fun src.invalid () Bool)
(declare-fun dst.class () (_ BitVec 2))
(declare-fun dst.value () (_ BitVec 16))
(declare-fun dst.invalid () Bool)
(assert
 (let (($x296 (and true (not (= (bvor arg1 (_ bv1 16)) (_ bv0 16))))))
 (let ((?x395 (ite $x296 (_ bv0 2) (ite (and true (= (bvor arg1 (_ bv1 16)) (_ bv0 16))) (_ bv1 2) (_ bv3 2)))))
 (= src.class ?x395))))
(assert
 (let ((?x446 (bvand (bvudiv arg0 (bvor arg1 (_ bv1 16))) (_ bv63 16))))
 (let (($x296 (and true (not (= (bvor arg1 (_ bv1 16)) (_ bv0 16))))))
 (let ((?x373 (ite $x296 ?x446 (_ bv0 16))))
 (= src.value ?x373)))))
(assert
 (= src.invalid (or (= src.class (_ bv3 2)))))
(assert
 (let (($x296 (and true (not (= (bvor arg1 (_ bv1 16)) (_ bv0 16))))))
 (let ((?x395 (ite $x296 (_ bv0 2) (ite (and true (= (bvor arg1 (_ bv1 16)) (_ bv0 16))) (_ bv1 2) (_ bv3 2)))))
 (= dst.class ?x395))))
(assert
 (let ((?x446 (bvand (bvudiv arg0 (bvor arg1 (_ bv1 16))) (_ bv63 16))))
 (let (($x296 (and true (not (= (bvor arg1 (_ bv1 16)) (_ bv0 16))))))
 (let ((?x373 (ite $x296 ?x446 (_ bv0 16))))
 (= dst.value ?x373)))))
(assert
 (= dst.invalid (or (= dst.class (_ bv3 2)))))
(assert
 (let (($x522 (= dst.class (_ bv0 2))))
(let (($x323 (= src.class (_ bv0 2))))
(or src.invalid dst.invalid (and (distinct src.class dst.class) true) (and $x323 $x522 (and (distinct src.value dst.value) true))))))
(check-sat)
