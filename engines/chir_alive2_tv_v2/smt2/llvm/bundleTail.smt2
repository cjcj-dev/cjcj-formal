; CHIR translation llvm @_CN6corpus10bundleTailHRNY_6BundleE bundleTail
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
 (let ((?x14 (ite true (_ bv0 2) (_ bv3 2))))
 (= src.class ?x14)))
(assert
 (let ((?x53 ((_ extract 31 0) arg0.image)))
 (let ((?x60 (bvxor ((_ sign_extend 16) ((_ extract 207 192) arg0.image)) ?x53)))
 (let ((?x457 (ite true ?x60 (_ bv0 32))))
 (= src.value ?x457)))))
(assert
 (= src.invalid (or (= src.class (_ bv3 2)))))
(assert
 (let ((?x14 (ite true (_ bv0 2) (_ bv3 2))))
 (= dst.class ?x14)))
(assert
 (let ((?x53 ((_ extract 31 0) arg0.image)))
 (let ((?x60 (bvxor ((_ sign_extend 16) ((_ extract 207 192) arg0.image)) ?x53)))
 (let ((?x457 (ite true ?x60 (_ bv0 32))))
 (= dst.value ?x457)))))
(assert
 (let (($x16 (and true false)))
 (let (($x284 (and true (and (distinct (bvand (bvadd arg0.base (_ bv0 64)) (_ bv0 64)) (_ bv0 64)) true))))
 (let (($x28 (and true (and (distinct (bvand (bvadd arg0.base (_ bv24 64)) (_ bv0 64)) (_ bv0 64)) true))))
 (let (($x427 (= dst.class (_ bv3 2))))
 (= dst.invalid (or $x427 $x16 $x16 $x28 $x16 $x284 $x16 $x16)))))))
(assert
 (let (($x426 (= dst.class (_ bv0 2))))
(let (($x464 (= src.class (_ bv0 2))))
(or src.invalid dst.invalid (and (distinct src.class dst.class) true) (and $x464 $x426 (and (distinct src.value dst.value) true))))))
(check-sat)
