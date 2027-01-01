; CHIR translation chir @_CN6corpus7divTestHaa divTest
; class 0 return, 1 arithmetic, 2 overflow, 3 incomplete
(set-logic QF_BV)
; benchmark generated from python API
(set-info :status unknown)
(declare-fun arg1 () (_ BitVec 8))
(declare-fun src.class () (_ BitVec 2))
(declare-fun arg0 () (_ BitVec 8))
(declare-fun src.value () (_ BitVec 8))
(declare-fun src.invalid () Bool)
(declare-fun dst.class () (_ BitVec 2))
(declare-fun dst.value () (_ BitVec 8))
(declare-fun dst.invalid () Bool)
(assert
 (let (($x517 (= arg1 (_ bv0 8))))
 (let (($x373 (not $x517)))
 (let (($x503 (and true $x373)))
 (let ((?x22 (ite $x503 (_ bv0 2) (ite (and true $x517) (_ bv1 2) (_ bv3 2)))))
 (= src.class ?x22))))))
(assert
 (let ((?x336 (bvsdiv arg0 arg1)))
 (let (($x517 (= arg1 (_ bv0 8))))
 (let (($x373 (not $x517)))
 (let (($x503 (and true $x373)))
 (let ((?x502 (ite $x503 ?x336 (_ bv0 8))))
 (= src.value ?x502)))))))
(assert
 (= src.invalid (or (= src.class (_ bv3 2)))))
(assert
 (let (($x517 (= arg1 (_ bv0 8))))
 (let (($x373 (not $x517)))
 (let (($x503 (and true $x373)))
 (let ((?x22 (ite $x503 (_ bv0 2) (ite (and true $x517) (_ bv1 2) (_ bv3 2)))))
 (= dst.class ?x22))))))
(assert
 (let ((?x336 (bvsdiv arg0 arg1)))
 (let (($x517 (= arg1 (_ bv0 8))))
 (let (($x373 (not $x517)))
 (let (($x503 (and true $x373)))
 (let ((?x502 (ite $x503 ?x336 (_ bv0 8))))
 (= dst.value ?x502)))))))
(assert
 (= dst.invalid (or (= dst.class (_ bv3 2)))))
(assert
 (let (($x535 (= dst.class (_ bv0 2))))
(let (($x500 (= src.class (_ bv0 2))))
(or src.invalid dst.invalid (and (distinct src.class dst.class) true) (and $x500 $x535 (and (distinct src.value dst.value) true))))))
(check-sat)
