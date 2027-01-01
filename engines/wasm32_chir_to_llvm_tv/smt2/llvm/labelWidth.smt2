; Wasm translation wasm32-js llvm @_CN6corpus10labelWidthHRNY_5LabelE labelWidth
; class 0 return, 1 arithmetic, 2 overflow, 3 incomplete
(set-logic QF_UFBV)
; benchmark generated from python API
(set-info :status unknown)
(declare-fun arg0.base () (_ BitVec 32))
(declare-fun src.class () (_ BitVec 2))
(declare-fun arg0.image () (_ BitVec 160))
(declare-fun src.value () (_ BitVec 64))
(declare-fun src.invalid () Bool)
(declare-fun dst.class () (_ BitVec 2))
(declare-fun dst.value () (_ BitVec 64))
(declare-fun dst.invalid () Bool)
(assert
 (and (distinct arg0.base (_ bv0 32)) true))
(assert
 (= (bvand arg0.base (_ bv3 32)) (_ bv0 32)))
(assert
 (bvule arg0.base (_ bv4294967276 32)))
(assert
 (let ((?x302 (ite true (_ bv0 2) (_ bv3 2))))
 (= src.class ?x302)))
(assert
 (let ((?x76 (bvadd ((_ zero_extend 32) ((_ extract 127 96) arg0.image)) ((_ zero_extend 56) ((_ extract 7 0) arg0.image)))))
 (let ((?x282 (ite true ?x76 (_ bv0 64))))
 (= src.value ?x282))))
(assert
 (= src.invalid (or (= src.class (_ bv3 2)))))
(assert
 (let ((?x302 (ite true (_ bv0 2) (_ bv3 2))))
 (= dst.class ?x302)))
(assert
 (let ((?x76 (bvadd ((_ zero_extend 32) ((_ extract 127 96) arg0.image)) ((_ zero_extend 56) ((_ extract 7 0) arg0.image)))))
 (let ((?x282 (ite true ?x76 (_ bv0 64))))
 (= dst.value ?x282))))
(assert
 (let (($x359 (and true false)))
 (let (($x296 (and true (and (distinct (bvand (bvadd arg0.base (_ bv0 32)) (_ bv0 32)) (_ bv0 32)) true))))
 (let (($x55 (and true (bvult (bvadd arg0.base (_ bv0 32)) arg0.base))))
 (let (($x216 (and true (and (distinct (bvand (bvadd arg0.base (_ bv12 32)) (_ bv0 32)) (_ bv0 32)) true))))
 (let (($x357 (and true (bvult (bvadd arg0.base (_ bv12 32)) arg0.base))))
 (let (($x111 (and true (and (distinct (bvand (bvadd arg0.base (_ bv8 32)) (_ bv0 32)) (_ bv0 32)) true))))
 (let (($x186 (and true (bvult (bvadd arg0.base (_ bv8 32)) arg0.base))))
 (let (($x39 (and true (and (distinct (bvand (bvadd arg0.base (_ bv4 32)) (_ bv0 32)) (_ bv0 32)) true))))
 (let (($x56 (and true (bvult (bvadd arg0.base (_ bv4 32)) arg0.base))))
 (let (($x31 (= dst.class (_ bv3 2))))
 (let (($x29 (or $x31 $x359 $x359 $x359 $x359 $x359 $x359 $x359 $x359 $x359 $x359 $x359 $x359 $x359 $x359 $x359 $x359 $x359 $x359 $x359 $x359 $x359 $x359 $x359 $x359 $x359 $x359 $x359 $x56 $x359 $x359 $x359 $x56 $x359 $x359 $x359 $x39 $x359 $x359 $x359 $x359 $x359 $x186 $x359 $x359 $x359 $x111 $x359 $x359 $x359 $x359 $x359 $x357 $x359 $x359 $x359 $x216 $x359 $x359 $x359 $x359 $x359 $x359 $x359 $x359 $x359 $x359 $x55 $x296 $x359 $x359 $x359 $x359)))
 (= dst.invalid $x29)))))))))))))
(assert
 (let (($x303 (= dst.class (_ bv0 2))))
(let (($x299 (= src.class (_ bv0 2))))
(or src.invalid dst.invalid (and (distinct src.class dst.class) true) (and $x299 $x303 (and (distinct src.value dst.value) true))))))
(check-sat)
