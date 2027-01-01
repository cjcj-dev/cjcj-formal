; CHIR translation chir @_CN6corpus9bundleSumHRNY_6BundleE bundleSum
; class 0 return, 1 arithmetic, 2 overflow, 3 incomplete
(set-logic QF_BV)
; benchmark generated from python API
(set-info :status unknown)
(declare-fun arg0.base () (_ BitVec 64))
(declare-fun src.class () (_ BitVec 2))
(declare-fun arg0.image () (_ BitVec 256))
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
 (bvule arg0.base (_ bv18446744073709551583 64)))
(assert
 (let ((?x15 (ite true (_ bv0 2) (_ bv3 2))))
 (= src.class ?x15)))
(assert
 (let ((?x33 ((_ extract 191 128) arg0.image)))
 (let ((?x275 (bvadd ?x33 ((_ sign_extend 32) ((_ extract 31 0) arg0.image)))))
 (let ((?x71 (ite true ?x275 (_ bv0 64))))
 (= src.value ?x71)))))
(assert
 (= src.invalid (or (= src.class (_ bv3 2)))))
(assert
 (let ((?x15 (ite true (_ bv0 2) (_ bv3 2))))
 (= dst.class ?x15)))
(assert
 (let ((?x33 ((_ extract 191 128) arg0.image)))
 (let ((?x275 (bvadd ?x33 ((_ sign_extend 32) ((_ extract 31 0) arg0.image)))))
 (let ((?x71 (ite true ?x275 (_ bv0 64))))
 (= dst.value ?x71)))))
(assert
 (= dst.invalid (or (= dst.class (_ bv3 2)))))
(assert
 (let (($x288 (= dst.class (_ bv0 2))))
(let (($x44 (= src.class (_ bv0 2))))
(or src.invalid dst.invalid (and (distinct src.class dst.class) true) (and $x44 $x288 (and (distinct src.value dst.value) true))))))
(check-sat)
