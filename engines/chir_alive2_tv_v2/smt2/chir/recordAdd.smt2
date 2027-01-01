; CHIR translation chir @_CN6corpus9recordAddHRNY_6RecordE recordAdd
; class 0 return, 1 arithmetic, 2 overflow, 3 incomplete
(set-logic QF_BV)
; benchmark generated from python API
(set-info :status unknown)
(declare-fun arg0.base () (_ BitVec 64))
(declare-fun src.class () (_ BitVec 2))
(declare-fun arg0.image () (_ BitVec 192))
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
 (bvule arg0.base (_ bv18446744073709551591 64)))
(assert
 (let ((?x581 (ite true (_ bv0 2) (_ bv3 2))))
 (= src.class ?x581)))
(assert
 (let ((?x544 ((_ extract 127 64) arg0.image)))
 (let ((?x380 (bvadd ?x544 ((_ sign_extend 48) ((_ extract 143 128) arg0.image)))))
 (let ((?x82 (ite true ?x380 (_ bv0 64))))
 (= src.value ?x82)))))
(assert
 (= src.invalid (or (= src.class (_ bv3 2)))))
(assert
 (let ((?x581 (ite true (_ bv0 2) (_ bv3 2))))
 (= dst.class ?x581)))
(assert
 (let ((?x544 ((_ extract 127 64) arg0.image)))
 (let ((?x380 (bvadd ?x544 ((_ sign_extend 48) ((_ extract 143 128) arg0.image)))))
 (let ((?x82 (ite true ?x380 (_ bv0 64))))
 (= dst.value ?x82)))))
(assert
 (= dst.invalid (or (= dst.class (_ bv3 2)))))
(assert
 (let (($x223 (= dst.class (_ bv0 2))))
(let (($x74 (= src.class (_ bv0 2))))
(or src.invalid dst.invalid (and (distinct src.class dst.class) true) (and $x74 $x223 (and (distinct src.value dst.value) true))))))
(check-sat)
