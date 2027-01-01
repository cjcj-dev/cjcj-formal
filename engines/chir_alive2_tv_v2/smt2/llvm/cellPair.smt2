; CHIR translation llvm @_CN6corpus8cellPairHCNY_4CellIlEY2_b cellPair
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
 (let ((?x426 (ite $x626 (_ bv0 2) (ite (not $x626) (_ bv0 2) (_ bv3 2)))))
 (= src.class ?x426))))
(assert
 (let ((?x424 ((_ extract 127 64) arg1.image)))
 (let ((?x625 (bvsub ?x424 ?x424)))
 (let (($x626 (= arg2 (_ bv1 1))))
 (let (($x628 (not $x626)))
 (let ((?x458 ((_ extract 127 64) arg0.image)))
 (let ((?x627 (bvsub ?x458 ?x424)))
 (let ((?x471 (ite $x626 ?x627 (ite $x628 ?x625 (_ bv0 64)))))
 (= src.value ?x471)))))))))
(assert
 (= src.invalid (or (= src.class (_ bv3 2)))))
(assert
 (let (($x626 (= arg2 (_ bv1 1))))
 (let ((?x426 (ite $x626 (_ bv0 2) (ite (not $x626) (_ bv0 2) (_ bv3 2)))))
 (= dst.class ?x426))))
(assert
 (let ((?x424 ((_ extract 127 64) arg1.image)))
 (let ((?x625 (bvsub ?x424 ?x424)))
 (let (($x626 (= arg2 (_ bv1 1))))
 (let (($x628 (not $x626)))
 (let ((?x458 ((_ extract 127 64) arg0.image)))
 (let ((?x627 (bvsub ?x458 ?x424)))
 (let ((?x471 (ite $x626 ?x627 (ite $x628 ?x625 (_ bv0 64)))))
 (= dst.value ?x471)))))))))
(assert
 (let (($x626 (= arg2 (_ bv1 1))))
 (let (($x637 (and $x626 false)))
 (let (($x633 (and (distinct (bvand (bvadd arg1.base (_ bv8 64)) (_ bv7 64)) (_ bv0 64)) true)))
 (let (($x639 (and $x626 $x633)))
 (let (($x638 (and $x626 (and (distinct (bvand (bvadd arg0.base (_ bv8 64)) (_ bv7 64)) (_ bv0 64)) true))))
 (let (($x628 (not $x626)))
 (let (($x635 (and $x628 false)))
 (let (($x636 (and $x628 $x633)))
 (let (($x634 (and true $x633)))
 (let (($x16 (and true false)))
 (let (($x467 (= dst.class (_ bv3 2))))
 (let (($x412 (or $x467 $x16 $x16 $x634 $x635 $x635 $x635 $x635 $x636 $x635 $x635 $x637 $x637 $x638 $x637 $x637 $x637 $x637 $x639 $x637 $x637)))
 (= dst.invalid $x412))))))))))))))
(assert
 (let (($x650 (= dst.class (_ bv0 2))))
(let (($x646 (= src.class (_ bv0 2))))
(or src.invalid dst.invalid (and (distinct src.class dst.class) true) (and $x646 $x650 (and (distinct src.value dst.value) true))))))
(check-sat)
