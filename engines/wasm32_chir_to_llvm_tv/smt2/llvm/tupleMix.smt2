; Wave 32 wasm32-js llvm @_CN4wave8tupleMixHT1_iT1_siEE tupleMix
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
 (let ((?x1037 (ite true (_ bv0 2) (_ bv3 2))))
 (= src.class ?x1037)))
(assert
 (let ((?x812 ((_ extract 95 64) arg0.image)))
 (let ((?x440 ((_ extract 31 0) arg0.image)))
 (let ((?x751 (bvxor ?x440 ?x812)))
 (let ((?x731 (ite true ?x751 (_ bv0 32))))
 (= src.value ?x731))))))
(assert
 (= src.invalid (or (= src.class (_ bv3 2)))))
(assert
 (let ((?x1037 (ite true (_ bv0 2) (_ bv3 2))))
 (= dst.class ?x1037)))
(assert
 (let ((?x812 ((_ extract 95 64) arg0.image)))
 (let ((?x440 ((_ extract 31 0) arg0.image)))
 (let ((?x751 (bvxor ?x440 ?x812)))
 (let ((?x731 (ite true ?x751 (_ bv0 32))))
 (= dst.value ?x731))))))
(assert
 (let (($x365 (and true false)))
 (let (($x623 (and true (and (distinct (bvand (bvadd arg0.base (_ bv8 32)) (_ bv0 32)) (_ bv0 32)) true))))
 (let (($x431 (and true (bvult (bvadd arg0.base (_ bv8 32)) arg0.base))))
 (let (($x804 (and true (bvult (bvadd arg0.base (_ bv4 32)) arg0.base))))
 (let (($x134 (and true (and (distinct (bvand (bvadd arg0.base (_ bv0 32)) (_ bv0 32)) (_ bv0 32)) true))))
 (let (($x296 (and true (bvult (bvadd arg0.base (_ bv0 32)) arg0.base))))
 (let (($x777 (= dst.class (_ bv3 2))))
 (let (($x388 (or $x777 $x365 $x365 $x365 $x296 $x134 $x365 $x365 $x365 $x804 $x365 $x365 $x365 $x431 $x623 $x365 $x365 $x365 $x365)))
 (= dst.invalid $x388))))))))))
(assert
 (let (($x760 (= dst.class (_ bv0 2))))
(let (($x1606 (= src.class (_ bv0 2))))
(or src.invalid dst.invalid (and (distinct src.class dst.class) true) (and $x1606 $x760 (and (distinct src.value dst.value) true))))))
(check-sat)
