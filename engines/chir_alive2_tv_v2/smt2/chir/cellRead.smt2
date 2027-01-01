; CHIR translation chir @_CN6corpus8cellReadHCNY_4CellIlE cellRead
; class 0 return, 1 arithmetic, 2 overflow, 3 incomplete
(set-logic QF_BV)
; benchmark generated from python API
(set-info :status unknown)
(declare-fun arg0.base () (_ BitVec 64))
(declare-fun src.class () (_ BitVec 2))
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
 (let ((?x639 (ite true (_ bv0 2) (_ bv3 2))))
 (= src.class ?x639)))
(assert
 (let ((?x458 ((_ extract 127 64) arg0.image)))
 (let ((?x397 (bvadd ?x458 (_ bv2 64))))
 (let ((?x637 (ite true ?x397 (_ bv0 64))))
 (= src.value ?x637)))))
(assert
 (= src.invalid (or (= src.class (_ bv3 2)))))
(assert
 (let ((?x639 (ite true (_ bv0 2) (_ bv3 2))))
 (= dst.class ?x639)))
(assert
 (let ((?x458 ((_ extract 127 64) arg0.image)))
 (let ((?x397 (bvadd ?x458 (_ bv2 64))))
 (let ((?x637 (ite true ?x397 (_ bv0 64))))
 (= dst.value ?x637)))))
(assert
 (= dst.invalid (or (= dst.class (_ bv3 2)))))
(assert
 (let (($x388 (= dst.class (_ bv0 2))))
(let (($x627 (= src.class (_ bv0 2))))
(or src.invalid dst.invalid (and (distinct src.class dst.class) true) (and $x627 $x388 (and (distinct src.value dst.value) true))))))
(check-sat)
