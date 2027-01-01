; CHIR translation llvm @_CN6corpus9tupleDeepHT1_T1_alET1_siEE tupleDeep
; class 0 return, 1 arithmetic, 2 overflow, 3 incomplete
(set-logic QF_BV)
; benchmark generated from python API
(set-info :status unknown)
(declare-fun arg0.base () (_ BitVec 64))
(declare-fun src.class () (_ BitVec 2))
(declare-fun arg0.image () (_ BitVec 192))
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
 (bvule arg0.base (_ bv18446744073709551591 64)))
(assert
 (let ((?x61 (ite true (_ bv0 2) (_ bv3 2))))
 (= src.class ?x61)))
(assert
 (let ((?x544 ((_ extract 127 64) arg0.image)))
 (let ((?x264 (bvadd ?x544 ((_ sign_extend 48) ((_ extract 143 128) arg0.image)))))
 (let ((?x431 (ite true ?x264 (_ bv0 64))))
 (= src.value ?x431)))))
(assert
 (= src.invalid (or (= src.class (_ bv3 2)))))
(assert
 (let ((?x61 (ite true (_ bv0 2) (_ bv3 2))))
 (= dst.class ?x61)))
(assert
 (let ((?x544 ((_ extract 127 64) arg0.image)))
 (let ((?x264 (bvadd ?x544 ((_ sign_extend 48) ((_ extract 143 128) arg0.image)))))
 (let ((?x431 (ite true ?x264 (_ bv0 64))))
 (= dst.value ?x431)))))
(assert
 (let (($x494 (and true false)))
 (let (($x90 (and true (and (distinct (bvand (bvadd arg0.base (_ bv16 64)) (_ bv0 64)) (_ bv0 64)) true))))
 (let (($x760 (and true (and (distinct (bvand (bvadd arg0.base (_ bv8 64)) (_ bv0 64)) (_ bv0 64)) true))))
 (let (($x404 (= dst.class (_ bv3 2))))
 (= dst.invalid (or $x404 $x494 $x494 $x760 $x494 $x494 $x90 $x494 $x494)))))))
(assert
 (let (($x102 (= dst.class (_ bv0 2))))
(let (($x397 (= src.class (_ bv0 2))))
(or src.invalid dst.invalid (and (distinct src.class dst.class) true) (and $x397 $x102 (and (distinct src.value dst.value) true))))))
(check-sat)
