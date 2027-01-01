; Wasm translation wasm32-js llvm @_CN6corpus9labelCodeHRNY_5LabelE label_field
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
 (let ((?x165 (ite true (_ bv0 2) (_ bv3 2))))
 (= src.class ?x165)))
(assert
 (let ((?x124 ((_ extract 159 128) arg0.image)))
 (let ((?x358 (ite true ?x124 (_ bv0 32))))
 (= src.value ?x358))))
(assert
 (= src.invalid (or (= src.class (_ bv3 2)))))
(assert
 (let ((?x165 (ite true (_ bv0 2) (_ bv3 2))))
 (= dst.class ?x165)))
(assert
 (let ((?x273 ((_ extract 63 32) arg0.image)))
 (let ((?x355 (ite true ?x273 (_ bv0 32))))
 (= dst.value ?x355))))
(assert
 (let (($x359 (and true false)))
 (let (($x39 (and true (and (distinct (bvand (bvadd arg0.base (_ bv4 32)) (_ bv0 32)) (_ bv0 32)) true))))
 (let (($x56 (and true (bvult (bvadd arg0.base (_ bv4 32)) arg0.base))))
 (let (($x82 (= dst.class (_ bv3 2))))
 (= dst.invalid (or $x82 $x359 $x359 $x359 $x56 $x39 $x359 $x359 $x359 $x359)))))))
(assert
 (let (($x345 (= dst.class (_ bv0 2))))
 (let (($x48 (= src.class (_ bv0 2))))
 (or src.invalid dst.invalid (and (distinct src.class dst.class) true) (and $x48 $x345 (and (distinct src.value dst.value) true))))))
(assert
 (not src.invalid))
(assert
 (and (distinct dst.class (_ bv3 2)) true))
(check-sat)
(get-model)
