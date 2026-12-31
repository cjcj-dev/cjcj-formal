; Wave 31 chir @_CN4wave7divTestHaa divTest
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
 (let (($x508 (= arg1 (_ bv0 8))))
 (let (($x373 (not $x508)))
 (let (($x388 (and true $x373)))
 (let ((?x22 (ite $x388 (_ bv0 2) (ite (and true $x508) (_ bv1 2) (_ bv3 2)))))
 (= src.class ?x22))))))
(assert
 (let ((?x514 (bvsdiv arg0 arg1)))
 (let (($x508 (= arg1 (_ bv0 8))))
 (let (($x373 (not $x508)))
 (let (($x388 (and true $x373)))
 (let ((?x502 (ite $x388 ?x514 (_ bv0 8))))
 (= src.value ?x502)))))))
(assert
 (= src.invalid (or (= src.class (_ bv3 2)))))
(assert
 (let (($x508 (= arg1 (_ bv0 8))))
 (let (($x373 (not $x508)))
 (let (($x388 (and true $x373)))
 (let ((?x22 (ite $x388 (_ bv0 2) (ite (and true $x508) (_ bv1 2) (_ bv3 2)))))
 (= dst.class ?x22))))))
(assert
 (let ((?x514 (bvsdiv arg0 arg1)))
 (let (($x508 (= arg1 (_ bv0 8))))
 (let (($x373 (not $x508)))
 (let (($x388 (and true $x373)))
 (let ((?x502 (ite $x388 ?x514 (_ bv0 8))))
 (= dst.value ?x502)))))))
(assert
 (= dst.invalid (or (= dst.class (_ bv3 2)))))
(assert
 (let (($x307 (= dst.class (_ bv0 2))))
(let (($x338 (= src.class (_ bv0 2))))
(or src.invalid dst.invalid (and (distinct src.class dst.class) true) (and $x338 $x307 (and (distinct src.value dst.value) true))))))
(check-sat)
