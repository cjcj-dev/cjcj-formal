; CHIR translation chir @_CN6corpus7cellXorHCNY_4CellIjEj cellXor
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
 (let ((?x425 (ite true (_ bv0 2) (_ bv3 2))))
 (= src.class ?x425)))
(assert
 (let ((?x636 ((_ extract 95 64) arg0.image)))
 (let ((?x638 (bvxor ?x636 arg1)))
 (let ((?x276 (ite true ?x638 (_ bv0 32))))
 (= src.value ?x276)))))
(assert
 (= src.invalid (or (= src.class (_ bv3 2)))))
(assert
 (let ((?x425 (ite true (_ bv0 2) (_ bv3 2))))
 (= dst.class ?x425)))
(assert
 (let ((?x636 ((_ extract 95 64) arg0.image)))
 (let ((?x638 (bvxor ?x636 arg1)))
 (let ((?x276 (ite true ?x638 (_ bv0 32))))
 (= dst.value ?x276)))))
(assert
 (= dst.invalid (or (= dst.class (_ bv3 2)))))
(assert
 (let (($x668 (= dst.class (_ bv0 2))))
(let (($x296 (= src.class (_ bv0 2))))
(or src.invalid dst.invalid (and (distinct src.class dst.class) true) (and $x296 $x668 (and (distinct src.value dst.value) true))))))
(check-sat)
