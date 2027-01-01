; Wasm translation wasm32-js llvm @_CN6corpus9labelCodeHRNY_5LabelE labelCode
; class 0 return, 1 arithmetic, 2 overflow, 3 incomplete
(set-logic QF_UFBV)
; benchmark generated from python API
(set-info :status unknown)
(declare-fun arg0.base () (_ BitVec 32))
(declare-fun src.class () (_ BitVec 2))
(declare-fun arg0.image () (_ BitVec 160))
(declare-fun src.value () (_ BitVec 32))
(declare-fun src.invalid () Bool)
(declare-fun dst.class () (_ BitVec 2))
(declare-fun dst.value () (_ BitVec 32))
(declare-fun dst.invalid () Bool)
(assert
 (and (distinct arg0.base (_ bv0 32)) true))
(assert
 (= (bvand arg0.base (_ bv3 32)) (_ bv0 32)))
(assert
 (bvule arg0.base (_ bv4294967276 32)))
(assert
 (let ((?x296 (ite true (_ bv0 2) (_ bv3 2))))
 (= src.class ?x296)))
(assert
 (let ((?x124 ((_ extract 159 128) arg0.image)))
 (let ((?x146 (ite true ?x124 (_ bv0 32))))
 (= src.value ?x146))))
(assert
 (= src.invalid (or (= src.class (_ bv3 2)))))
(assert
 (let ((?x296 (ite true (_ bv0 2) (_ bv3 2))))
 (= dst.class ?x296)))
(assert
 (let ((?x124 ((_ extract 159 128) arg0.image)))
 (let ((?x146 (ite true ?x124 (_ bv0 32))))
 (= dst.value ?x146))))
(assert
 (let (($x359 (and true false)))
 (let (($x300 (and true (and (distinct (bvand (bvadd arg0.base (_ bv16 32)) (_ bv0 32)) (_ bv0 32)) true))))
 (let (($x362 (and true (bvult (bvadd arg0.base (_ bv16 32)) arg0.base))))
 (let (($x76 (= dst.class (_ bv3 2))))
 (= dst.invalid (or $x76 $x359 $x359 $x359 $x362 $x300 $x359 $x359 $x359 $x359)))))))
(assert
 (let (($x324 (= dst.class (_ bv0 2))))
(let (($x210 (= src.class (_ bv0 2))))
(or src.invalid dst.invalid (and (distinct src.class dst.class) true) (and $x210 $x324 (and (distinct src.value dst.value) true))))))
(check-sat)
