; CHIR translation llvm @_CN6corpus8cellReadHCNY_4CellIlE object_header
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
 (let ((?x628 (ite true (_ bv0 2) (_ bv3 2))))
 (= src.class ?x628)))
(assert
 (let ((?x458 ((_ extract 127 64) arg0.image)))
 (let ((?x397 (bvadd ?x458 (_ bv2 64))))
 (let ((?x388 (ite true ?x397 (_ bv0 64))))
 (= src.value ?x388)))))
(assert
 (= src.invalid (or (= src.class (_ bv3 2)))))
(assert
 (let ((?x628 (ite true (_ bv0 2) (_ bv3 2))))
 (= dst.class ?x628)))
(assert
 (let ((?x666 ((_ extract 63 0) arg0.image)))
 (let ((?x61 (bvadd ?x666 (_ bv2 64))))
 (let ((?x451 (ite true ?x61 (_ bv0 64))))
 (= dst.value ?x451)))))
(assert
 (let (($x16 (and true false)))
 (let (($x629 (and true (and (distinct (bvand (bvadd arg0.base (_ bv0 64)) (_ bv7 64)) (_ bv0 64)) true))))
 (let (($x342 (= dst.class (_ bv3 2))))
 (= dst.invalid (or $x342 $x16 $x16 $x629 $x16 $x16))))))
(assert
 (let (($x646 (= dst.class (_ bv0 2))))
 (let (($x297 (= src.class (_ bv0 2))))
 (or src.invalid dst.invalid (and (distinct src.class dst.class) true) (and $x297 $x646 (and (distinct src.value dst.value) true))))))
(assert
 (not src.invalid))
(assert
 (and (distinct dst.class (_ bv3 2)) true))
(check-sat)
(get-model)
