; Wasm translation wasm32-js llvm @_CN6corpus8tupleMixHT1_iT1_siEE tupleMix
; class 0 return, 1 arithmetic, 2 overflow, 3 incomplete
(set-logic QF_UFBV)
; benchmark generated from python API
(set-info :status unknown)
(declare-fun arg0.base () (_ BitVec 32))
(declare-fun src.class () (_ BitVec 2))
(declare-fun arg0.image () (_ BitVec 96))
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
 (bvule arg0.base (_ bv4294967284 32)))
(assert
 (let ((?x1403 (ite true (_ bv0 2) (_ bv3 2))))
 (= src.class ?x1403)))
(assert
 (let ((?x527 ((_ extract 95 64) arg0.image)))
 (let ((?x467 ((_ extract 31 0) arg0.image)))
 (let ((?x188 (bvxor ?x467 ?x527)))
 (let ((?x1073 (ite true ?x188 (_ bv0 32))))
 (= src.value ?x1073))))))
(assert
 (= src.invalid (or (= src.class (_ bv3 2)))))
(assert
 (let ((?x1403 (ite true (_ bv0 2) (_ bv3 2))))
 (= dst.class ?x1403)))
(assert
 (let ((?x527 ((_ extract 95 64) arg0.image)))
 (let ((?x467 ((_ extract 31 0) arg0.image)))
 (let ((?x188 (bvxor ?x467 ?x527)))
 (let ((?x1073 (ite true ?x188 (_ bv0 32))))
 (= dst.value ?x1073))))))
(assert
 (let (($x365 (and true false)))
 (let (($x908 (and true (and (distinct (bvand (bvadd arg0.base (_ bv8 32)) (_ bv0 32)) (_ bv0 32)) true))))
 (let (($x496 (and true (bvult (bvadd arg0.base (_ bv8 32)) arg0.base))))
 (let (($x750 (and true (bvult (bvadd arg0.base (_ bv4 32)) arg0.base))))
 (let (($x297 (and true (and (distinct (bvand (bvadd arg0.base (_ bv0 32)) (_ bv0 32)) (_ bv0 32)) true))))
 (let (($x613 (and true (bvult (bvadd arg0.base (_ bv0 32)) arg0.base))))
 (let (($x504 (= dst.class (_ bv3 2))))
 (let (($x544 (or $x504 $x365 $x365 $x365 $x613 $x297 $x365 $x365 $x365 $x750 $x365 $x365 $x365 $x496 $x908 $x365 $x365 $x365 $x365)))
 (= dst.invalid $x544))))))))))
(assert
 (let (($x1207 (= dst.class (_ bv0 2))))
(let (($x632 (= src.class (_ bv0 2))))
(or src.invalid dst.invalid (and (distinct src.class dst.class) true) (and $x632 $x1207 (and (distinct src.value dst.value) true))))))
(check-sat)
