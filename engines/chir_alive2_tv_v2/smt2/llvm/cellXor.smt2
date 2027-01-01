; CHIR translation llvm @_CN6corpus7cellXorHCNY_4CellIjEj cellXor
; class 0 return, 1 arithmetic, 2 overflow, 3 incomplete
(set-logic QF_BV)
; benchmark generated from python API
(set-info :status unknown)
(declare-fun arg0.base () (_ BitVec 64))
(declare-fun src.class () (_ BitVec 2))
(declare-fun arg1 () (_ BitVec 32))
(declare-fun arg0.image () (_ BitVec 96))
(declare-fun src.value () (_ BitVec 32))
(declare-fun src.invalid () Bool)
(declare-fun dst.class () (_ BitVec 2))
(declare-fun dst.value () (_ BitVec 32))
(declare-fun dst.invalid () Bool)
(assert
 (and (distinct arg0.base (_ bv0 64)) true))
(assert
 (= (bvand arg0.base (_ bv7 64)) (_ bv0 64)))
(assert
 (bvule arg0.base (_ bv18446744073709551603 64)))
(assert
 (let ((?x471 (ite true (_ bv0 2) (_ bv3 2))))
 (= src.class ?x471)))
(assert
 (let ((?x636 ((_ extract 95 64) arg0.image)))
 (let ((?x638 (bvxor ?x636 arg1)))
 (let ((?x296 (ite true ?x638 (_ bv0 32))))
 (= src.value ?x296)))))
(assert
 (= src.invalid (or (= src.class (_ bv3 2)))))
(assert
 (let ((?x471 (ite true (_ bv0 2) (_ bv3 2))))
 (= dst.class ?x471)))
(assert
 (let ((?x636 ((_ extract 95 64) arg0.image)))
 (let ((?x638 (bvxor ?x636 arg1)))
 (let ((?x296 (ite true ?x638 (_ bv0 32))))
 (= dst.value ?x296)))))
(assert
 (let (($x16 (and true false)))
 (let (($x403 (and true (and (distinct (bvand (bvadd arg0.base (_ bv8 64)) (_ bv7 64)) (_ bv0 64)) true))))
 (let (($x388 (= dst.class (_ bv3 2))))
 (= dst.invalid (or $x388 $x16 $x16 $x403 $x16 $x16))))))
(assert
 (let (($x12 (= dst.class (_ bv0 2))))
(let (($x627 (= src.class (_ bv0 2))))
(or src.invalid dst.invalid (and (distinct src.class dst.class) true) (and $x627 $x12 (and (distinct src.value dst.value) true))))))
(check-sat)
