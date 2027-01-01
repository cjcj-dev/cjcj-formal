; Wasm translation wasm32-js llvm @_CN6corpus9recordAddHRNY_6RecordE alignment
; class 0 return, 1 arithmetic, 2 overflow, 3 incomplete
(set-logic QF_UFBV)
; benchmark generated from python API
(set-info :status unknown)
(declare-fun arg0.base () (_ BitVec 32))
(declare-fun src.class () (_ BitVec 2))
(declare-fun arg0.image () (_ BitVec 192))
(declare-fun src.value () (_ BitVec 64))
(declare-fun src.invalid () Bool)
(declare-fun dst.class () (_ BitVec 2))
(declare-fun dst.value () (_ BitVec 64))
(declare-fun dst.invalid () Bool)
(assert
 (and (distinct arg0.base (_ bv0 32)) true))
(assert
 (= (bvand arg0.base (_ bv7 32)) (_ bv0 32)))
(assert
 (bvule arg0.base (_ bv4294967272 32)))
(assert
 (let ((?x479 (ite true (_ bv0 2) (_ bv3 2))))
 (= src.class ?x479)))
(assert
 (let ((?x654 ((_ extract 127 64) arg0.image)))
 (let ((?x478 (bvadd ?x654 ((_ sign_extend 48) ((_ extract 143 128) arg0.image)))))
 (let ((?x62 (ite true ?x478 (_ bv0 64))))
 (= src.value ?x62)))))
(assert
 (= src.invalid (or (= src.class (_ bv3 2)))))
(assert
 (let ((?x479 (ite true (_ bv0 2) (_ bv3 2))))
 (= dst.class ?x479)))
(assert
 (let ((?x654 ((_ extract 127 64) arg0.image)))
 (let ((?x478 (bvadd ?x654 ((_ sign_extend 48) ((_ extract 143 128) arg0.image)))))
 (let ((?x62 (ite true ?x478 (_ bv0 64))))
 (= dst.value ?x62)))))
(assert
 (let (($x686 (and true false)))
 (let (($x360 (and true (and (distinct (bvand (bvadd arg0.base (_ bv16 32)) (_ bv0 32)) (_ bv0 32)) true))))
 (let (($x591 (and true (bvult (bvadd arg0.base (_ bv16 32)) arg0.base))))
 (let (($x484 (and true (and (distinct (bvand (bvadd arg0.base (_ bv8 32)) (_ bv15 32)) (_ bv0 32)) true))))
 (let (($x690 (and true (bvult (bvadd arg0.base (_ bv8 32)) arg0.base))))
 (let (($x435 (= dst.class (_ bv3 2))))
 (let (($x562 (or $x435 $x686 $x686 $x686 $x690 $x484 $x686 $x686 $x686 $x591 $x360 $x686 $x686 $x686 $x686)))
 (= dst.invalid $x562)))))))))
(assert
 (let (($x429 (= dst.class (_ bv0 2))))
 (let (($x398 (= src.class (_ bv0 2))))
 (or src.invalid dst.invalid (and (distinct src.class dst.class) true) (and $x398 $x429 (and (distinct src.value dst.value) true))))))
(assert
 (not src.invalid))
(assert
 (and (distinct dst.class (_ bv3 2)) true))
(check-sat)
(get-model)
