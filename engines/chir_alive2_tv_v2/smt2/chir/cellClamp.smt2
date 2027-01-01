; CHIR translation chir @_CN6corpus9cellClampHCNY_4CellIsEs cellClamp
; class 0 return, 1 arithmetic, 2 overflow, 3 incomplete
(set-logic QF_BV)
; benchmark generated from python API
(set-info :status unknown)
(declare-fun arg0.base () (_ BitVec 64))
(declare-fun arg0.image () (_ BitVec 80))
(declare-fun arg1 () (_ BitVec 16))
(declare-fun src.class () (_ BitVec 2))
(declare-fun src.value () (_ BitVec 16))
(declare-fun src.invalid () Bool)
(declare-fun dst.class () (_ BitVec 2))
(declare-fun dst.value () (_ BitVec 16))
(declare-fun dst.invalid () Bool)
(assert
 (and (distinct arg0.base (_ bv0 64)) true))
(assert
 (= (bvand arg0.base (_ bv7 64)) (_ bv0 64)))
(assert
 (bvule arg0.base (_ bv18446744073709551605 64)))
(assert
 (let ((?x464 ((_ extract 79 64) arg0.image)))
 (let (($x356 (bvsle arg1 ?x464)))
 (let ((?x462 (ite $x356 (_ bv0 2) (ite (not $x356) (_ bv0 2) (_ bv3 2)))))
 (= src.class ?x462)))))
(assert
 (let ((?x464 ((_ extract 79 64) arg0.image)))
 (let (($x356 (bvsle arg1 ?x464)))
 (let (($x402 (not $x356)))
 (let ((?x410 (ite $x356 arg1 (ite $x402 ?x464 (_ bv0 16)))))
 (= src.value ?x410))))))
(assert
 (= src.invalid (or (= src.class (_ bv3 2)))))
(assert
 (let ((?x464 ((_ extract 79 64) arg0.image)))
 (let (($x356 (bvsle arg1 ?x464)))
 (let ((?x75 (ite $x356 (_ bv0 2) (_ bv3 2))))
 (let (($x402 (not $x356)))
 (let ((?x431 (ite $x402 (_ bv0 2) ?x75)))
 (= dst.class ?x431)))))))
(assert
 (let ((?x464 ((_ extract 79 64) arg0.image)))
 (let (($x356 (bvsle arg1 ?x464)))
 (let ((?x428 (ite $x356 arg1 (_ bv0 16))))
 (let (($x402 (not $x356)))
 (let ((?x325 (ite $x402 ?x464 ?x428)))
 (= dst.value ?x325)))))))
(assert
 (= dst.invalid (or (= dst.class (_ bv3 2)))))
(assert
 (let (($x320 (= dst.class (_ bv0 2))))
(let (($x51 (= src.class (_ bv0 2))))
(or src.invalid dst.invalid (and (distinct src.class dst.class) true) (and $x51 $x320 (and (distinct src.value dst.value) true))))))
(check-sat)
