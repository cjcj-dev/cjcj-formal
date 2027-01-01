; CHIR translation chir @_CN6corpus10bundleTailHRNY_6BundleE bundleTail
; class 0 return, 1 arithmetic, 2 overflow, 3 incomplete
(set-logic QF_BV)
; benchmark generated from python API
(set-info :status unknown)
(declare-fun arg0.base () (_ BitVec 64))
(declare-fun src.class () (_ BitVec 2))
(declare-fun arg0.image () (_ BitVec 256))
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
 (bvule arg0.base (_ bv18446744073709551583 64)))
(assert
 (let ((?x22 (ite true (_ bv0 2) (_ bv3 2))))
 (= src.class ?x22)))
(assert
 (let ((?x53 ((_ extract 31 0) arg0.image)))
 (let ((?x60 (bvxor ((_ sign_extend 16) ((_ extract 207 192) arg0.image)) ?x53)))
 (let ((?x306 (ite true ?x60 (_ bv0 32))))
 (= src.value ?x306)))))
(assert
 (= src.invalid (or (= src.class (_ bv3 2)))))
(assert
 (let ((?x22 (ite true (_ bv0 2) (_ bv3 2))))
 (= dst.class ?x22)))
(assert
 (let ((?x53 ((_ extract 31 0) arg0.image)))
 (let ((?x60 (bvxor ((_ sign_extend 16) ((_ extract 207 192) arg0.image)) ?x53)))
 (let ((?x306 (ite true ?x60 (_ bv0 32))))
 (= dst.value ?x306)))))
(assert
 (= dst.invalid (or (= dst.class (_ bv3 2)))))
(assert
 (let (($x457 (= dst.class (_ bv0 2))))
(let (($x14 (= src.class (_ bv0 2))))
(or src.invalid dst.invalid (and (distinct src.class dst.class) true) (and $x14 $x457 (and (distinct src.value dst.value) true))))))
(check-sat)
