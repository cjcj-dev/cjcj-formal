; CHIR translation chir @_CN6corpus9bundleTagHRNY_6BundleE bundleTag
; class 0 return, 1 arithmetic, 2 overflow, 3 incomplete
(set-logic QF_BV)
; benchmark generated from python API
(set-info :status unknown)
(declare-fun arg0.base () (_ BitVec 64))
(declare-fun src.class () (_ BitVec 2))
(declare-fun arg0.image () (_ BitVec 256))
(declare-fun src.value () (_ BitVec 8))
(declare-fun src.invalid () Bool)
(declare-fun dst.class () (_ BitVec 2))
(declare-fun dst.value () (_ BitVec 8))
(declare-fun dst.invalid () Bool)
(assert
 (and (distinct arg0.base (_ bv0 64)) true))
(assert
 (= (bvand arg0.base (_ bv7 64)) (_ bv0 64)))
(assert
 (bvule arg0.base (_ bv18446744073709551583 64)))
(assert
 (let ((?x308 (ite true (_ bv0 2) (_ bv3 2))))
 (= src.class ?x308)))
(assert
 (let ((?x46 ((_ extract 71 64) arg0.image)))
 (let ((?x275 (ite true ?x46 (_ bv0 8))))
 (= src.value ?x275))))
(assert
 (= src.invalid (or (= src.class (_ bv3 2)))))
(assert
 (let ((?x308 (ite true (_ bv0 2) (_ bv3 2))))
 (= dst.class ?x308)))
(assert
 (let ((?x46 ((_ extract 71 64) arg0.image)))
 (let ((?x275 (ite true ?x46 (_ bv0 8))))
 (= dst.value ?x275))))
(assert
 (= dst.invalid (or (= dst.class (_ bv3 2)))))
(assert
 (let (($x27 (= dst.class (_ bv0 2))))
(let (($x19 (= src.class (_ bv0 2))))
(or src.invalid dst.invalid (and (distinct src.class dst.class) true) (and $x19 $x27 (and (distinct src.value dst.value) true))))))
(check-sat)
