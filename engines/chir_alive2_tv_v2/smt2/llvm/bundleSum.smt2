; CHIR translation llvm @_CN6corpus9bundleSumHRNY_6BundleE bundleSum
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
 (let ((?x14 (ite true (_ bv0 2) (_ bv3 2))))
 (= src.class ?x14)))
(assert
 (let ((?x33 ((_ extract 191 128) arg0.image)))
 (let ((?x275 (bvadd ?x33 ((_ sign_extend 32) ((_ extract 31 0) arg0.image)))))
 (let ((?x44 (ite true ?x275 (_ bv0 64))))
 (= src.value ?x44)))))
(assert
 (= src.invalid (or (= src.class (_ bv3 2)))))
(assert
 (let ((?x14 (ite true (_ bv0 2) (_ bv3 2))))
 (= dst.class ?x14)))
(assert
 (let ((?x33 ((_ extract 191 128) arg0.image)))
 (let ((?x275 (bvadd ?x33 ((_ sign_extend 32) ((_ extract 31 0) arg0.image)))))
 (let ((?x44 (ite true ?x275 (_ bv0 64))))
 (= dst.value ?x44)))))
(assert
 (let (($x16 (and true false)))
 (let (($x284 (and true (and (distinct (bvand (bvadd arg0.base (_ bv0 64)) (_ bv0 64)) (_ bv0 64)) true))))
 (let (($x280 (and true (and (distinct (bvand (bvadd arg0.base (_ bv16 64)) (_ bv0 64)) (_ bv0 64)) true))))
 (let (($x70 (= dst.class (_ bv3 2))))
 (= dst.invalid (or $x70 $x16 $x16 $x280 $x16 $x284 $x16 $x16)))))))
(assert
 (let (($x7 (= dst.class (_ bv0 2))))
(let (($x18 (= src.class (_ bv0 2))))
(or src.invalid dst.invalid (and (distinct src.class dst.class) true) (and $x18 $x7 (and (distinct src.value dst.value) true))))))
(check-sat)
