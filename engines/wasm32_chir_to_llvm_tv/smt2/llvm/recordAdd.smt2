; Wasm translation wasm32-js llvm @_CN6corpus9recordAddHRNY_6RecordE recordAdd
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
 (let ((?x226 (ite true (_ bv0 2) (_ bv3 2))))
 (= src.class ?x226)))
(assert
 (let ((?x654 ((_ extract 127 64) arg0.image)))
 (let ((?x478 (bvadd ?x654 ((_ sign_extend 48) ((_ extract 143 128) arg0.image)))))
 (let ((?x434 (ite true ?x478 (_ bv0 64))))
 (= src.value ?x434)))))
(assert
 (= src.invalid (or (= src.class (_ bv3 2)))))
(assert
 (let ((?x226 (ite true (_ bv0 2) (_ bv3 2))))
 (= dst.class ?x226)))
(assert
 (let ((?x654 ((_ extract 127 64) arg0.image)))
 (let ((?x478 (bvadd ?x654 ((_ sign_extend 48) ((_ extract 143 128) arg0.image)))))
 (let ((?x434 (ite true ?x478 (_ bv0 64))))
 (= dst.value ?x434)))))
(assert
 (let (($x686 (and true false)))
 (let (($x360 (and true (and (distinct (bvand (bvadd arg0.base (_ bv16 32)) (_ bv0 32)) (_ bv0 32)) true))))
 (let (($x591 (and true (bvult (bvadd arg0.base (_ bv16 32)) arg0.base))))
 (let (($x1056 (and true (and (distinct (bvand (bvadd arg0.base (_ bv8 32)) (_ bv0 32)) (_ bv0 32)) true))))
 (let (($x690 (and true (bvult (bvadd arg0.base (_ bv8 32)) arg0.base))))
 (let (($x422 (= dst.class (_ bv3 2))))
 (let (($x656 (or $x422 $x686 $x686 $x686 $x690 $x1056 $x686 $x686 $x686 $x591 $x360 $x686 $x686 $x686 $x686)))
 (= dst.invalid $x656)))))))))
(assert
 (let (($x367 (= dst.class (_ bv0 2))))
(let (($x379 (= src.class (_ bv0 2))))
(or src.invalid dst.invalid (and (distinct src.class dst.class) true) (and $x379 $x367 (and (distinct src.value dst.value) true))))))
(check-sat)
