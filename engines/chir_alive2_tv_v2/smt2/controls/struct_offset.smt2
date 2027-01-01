; CHIR translation llvm @_CN6corpus9bundleSumHRNY_6BundleE struct_offset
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
 (let ((?x6 (ite true (_ bv0 2) (_ bv3 2))))
 (= src.class ?x6)))
(assert
 (let ((?x53 ((_ extract 31 0) arg0.image)))
 (let ((?x274 ((_ sign_extend 32) ?x53)))
 (let ((?x33 ((_ extract 191 128) arg0.image)))
 (let ((?x275 (bvadd ?x33 ?x274)))
 (let ((?x288 (ite true ?x275 (_ bv0 64))))
 (= src.value ?x288)))))))
(assert
 (= src.invalid (or (= src.class (_ bv3 2)))))
(assert
 (let ((?x6 (ite true (_ bv0 2) (_ bv3 2))))
 (= dst.class ?x6)))
(assert
 (let ((?x53 ((_ extract 31 0) arg0.image)))
 (let ((?x274 ((_ sign_extend 32) ?x53)))
 (let ((?x13 ((_ extract 127 64) arg0.image)))
 (let ((?x39 (bvadd ?x13 ?x274)))
 (let ((?x287 (ite true ?x39 (_ bv0 64))))
 (= dst.value ?x287)))))))
(assert
 (let (($x16 (and true false)))
 (let (($x284 (and true (and (distinct (bvand (bvadd arg0.base (_ bv0 64)) (_ bv0 64)) (_ bv0 64)) true))))
 (let (($x297 (and true (and (distinct (bvand (bvadd arg0.base (_ bv8 64)) (_ bv0 64)) (_ bv0 64)) true))))
 (let (($x36 (= dst.class (_ bv3 2))))
 (= dst.invalid (or $x36 $x16 $x16 $x297 $x16 $x284 $x16 $x16)))))))
(assert
 (let (($x307 (= dst.class (_ bv0 2))))
 (let (($x62 (= src.class (_ bv0 2))))
 (or src.invalid dst.invalid (and (distinct src.class dst.class) true) (and $x62 $x307 (and (distinct src.value dst.value) true))))))
(assert
 (not src.invalid))
(assert
 (and (distinct dst.class (_ bv3 2)) true))
(check-sat)
(get-model)
