; CHIR translation chir @_CN6corpus8cellPairHCNY_4CellIlEY2_b cellPair
; class 0 return, 1 arithmetic, 2 overflow, 3 incomplete
(set-logic QF_BV)
; benchmark generated from python API
(set-info :status unknown)
(declare-fun arg0.base () (_ BitVec 64))
(declare-fun arg1.base () (_ BitVec 64))
(declare-fun arg2 () (_ BitVec 1))
(declare-fun src.class () (_ BitVec 2))
(declare-fun arg1.image () (_ BitVec 128))
(declare-fun arg0.image () (_ BitVec 128))
(declare-fun src.value () (_ BitVec 64))
(declare-fun src.invalid () Bool)
(declare-fun dst.class () (_ BitVec 2))
(declare-fun dst.value () (_ BitVec 64))
(declare-fun dst.invalid () Bool)
(assert
 (and (distinct arg0.base (_ bv0 64)) true))
(assert
 (= (bvand arg0.base (_ bv7 64)) (_ bv0 64)))
(assert
 (bvule arg0.base (_ bv18446744073709551599 64)))
(assert
 (and (distinct arg1.base (_ bv0 64)) true))
(assert
 (= (bvand arg1.base (_ bv7 64)) (_ bv0 64)))
(assert
 (bvule arg1.base (_ bv18446744073709551599 64)))
(assert
 (let (($x626 (= arg2 (_ bv1 1))))
 (let ((?x365 (ite $x626 (_ bv0 2) (_ bv3 2))))
 (let (($x628 (not $x626)))
 (let ((?x477 (ite $x628 (_ bv0 2) ?x365)))
 (= src.class ?x477))))))
(assert
 (let ((?x424 ((_ extract 127 64) arg1.image)))
 (let ((?x458 ((_ extract 127 64) arg0.image)))
 (let ((?x627 (bvsub ?x458 ?x424)))
 (let (($x626 (= arg2 (_ bv1 1))))
 (let ((?x625 (bvsub ?x424 ?x424)))
 (let (($x628 (not $x626)))
 (let ((?x308 (ite $x628 ?x625 (ite $x626 ?x627 (_ bv0 64)))))
 (= src.value ?x308)))))))))
(assert
 (= src.invalid (or (= src.class (_ bv3 2)))))
(assert
 (let (($x626 (= arg2 (_ bv1 1))))
 (let ((?x8 (ite $x626 (_ bv0 2) (ite (not $x626) (_ bv0 2) (_ bv3 2)))))
 (= dst.class ?x8))))
(assert
 (let ((?x424 ((_ extract 127 64) arg1.image)))
 (let ((?x625 (bvsub ?x424 ?x424)))
 (let (($x626 (= arg2 (_ bv1 1))))
 (let (($x628 (not $x626)))
 (let ((?x458 ((_ extract 127 64) arg0.image)))
 (let ((?x627 (bvsub ?x458 ?x424)))
 (let ((?x44 (ite $x626 ?x627 (ite $x628 ?x625 (_ bv0 64)))))
 (= dst.value ?x44)))))))))
(assert
 (= dst.invalid (or (= dst.class (_ bv3 2)))))
(assert
 (let (($x426 (= dst.class (_ bv0 2))))
(let (($x409 (= src.class (_ bv0 2))))
(or src.invalid dst.invalid (and (distinct src.class dst.class) true) (and $x409 $x426 (and (distinct src.value dst.value) true))))))
(check-sat)
