; Wave 32 wasm32-js llvm @_CN4wave9tupleDeepHT1_T1_alET1_siEE tupleDeep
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
 (let ((?x697 (ite true (_ bv0 2) (_ bv3 2))))
 (= src.class ?x697)))
(assert
 (let ((?x594 ((_ extract 127 64) arg0.image)))
 (let ((?x731 (bvadd ?x594 ((_ sign_extend 48) ((_ extract 143 128) arg0.image)))))
 (let ((?x413 (ite true ?x731 (_ bv0 64))))
 (= src.value ?x413)))))
(assert
 (= src.invalid (or (= src.class (_ bv3 2)))))
(assert
 (let ((?x697 (ite true (_ bv0 2) (_ bv3 2))))
 (= dst.class ?x697)))
(assert
 (let ((?x594 ((_ extract 127 64) arg0.image)))
 (let ((?x731 (bvadd ?x594 ((_ sign_extend 48) ((_ extract 143 128) arg0.image)))))
 (let ((?x413 (ite true ?x731 (_ bv0 64))))
 (= dst.value ?x413)))))
(assert
 (let (($x365 (and true false)))
 (let (($x996 (and true (and (distinct (bvand (bvadd arg0.base (_ bv16 32)) (_ bv0 32)) (_ bv0 32)) true))))
 (let (($x645 (and true (bvult (bvadd arg0.base (_ bv16 32)) arg0.base))))
 (let (($x623 (and true (and (distinct (bvand (bvadd arg0.base (_ bv8 32)) (_ bv0 32)) (_ bv0 32)) true))))
 (let (($x431 (and true (bvult (bvadd arg0.base (_ bv8 32)) arg0.base))))
 (let (($x296 (and true (bvult (bvadd arg0.base (_ bv0 32)) arg0.base))))
 (let (($x1176 (= dst.class (_ bv3 2))))
 (let (($x1069 (or $x1176 $x365 $x365 $x365 $x296 $x365 $x365 $x365 $x431 $x623 $x365 $x365 $x365 $x645 $x365 $x365 $x365 $x645 $x996 $x365 $x365 $x365 $x365)))
 (= dst.invalid $x1069))))))))))
(assert
 (let (($x988 (= dst.class (_ bv0 2))))
(let (($x1046 (= src.class (_ bv0 2))))
(or src.invalid dst.invalid (and (distinct src.class dst.class) true) (and $x1046 $x988 (and (distinct src.value dst.value) true))))))
(check-sat)
