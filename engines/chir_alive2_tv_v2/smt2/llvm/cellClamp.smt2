; CHIR translation llvm @_CN6corpus9cellClampHCNY_4CellIsEs cellClamp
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
 (let ((?x51 (ite $x356 (_ bv0 2) (_ bv3 2))))
 (let (($x402 (not $x356)))
 (let ((?x386 (ite $x402 (_ bv0 2) ?x51)))
 (= src.class ?x386)))))))
(assert
 (let ((?x464 ((_ extract 79 64) arg0.image)))
 (let (($x356 (bvsle arg1 ?x464)))
 (let ((?x320 (ite $x356 arg1 (_ bv0 16))))
 (let (($x402 (not $x356)))
 (let ((?x290 (ite $x402 ?x464 ?x320)))
 (= src.value ?x290)))))))
(assert
 (= src.invalid (or (= src.class (_ bv3 2)))))
(assert
 (let ((?x464 ((_ extract 79 64) arg0.image)))
 (let (($x356 (bvsle arg1 ?x464)))
 (let ((?x51 (ite $x356 (_ bv0 2) (_ bv3 2))))
 (let (($x402 (not $x356)))
 (let ((?x386 (ite $x402 (_ bv0 2) ?x51)))
 (= dst.class ?x386)))))))
(assert
 (let ((?x464 ((_ extract 79 64) arg0.image)))
 (let (($x356 (bvsle arg1 ?x464)))
 (let ((?x320 (ite $x356 arg1 (_ bv0 16))))
 (let (($x402 (not $x356)))
 (let ((?x290 (ite $x402 ?x464 ?x320)))
 (= dst.value ?x290)))))))
(assert
 (let ((?x464 ((_ extract 79 64) arg0.image)))
 (let (($x356 (bvsle arg1 ?x464)))
 (let (($x402 (not $x356)))
 (let (($x407 (and $x402 false)))
 (let (($x19 (and (distinct (bvand (bvadd arg0.base (_ bv8 64)) (_ bv7 64)) (_ bv0 64)) true)))
 (let (($x478 (and $x402 $x19)))
 (let (($x275 (and $x356 false)))
 (let (($x332 (and true $x19)))
 (let (($x16 (and true false)))
 (let (($x436 (= dst.class (_ bv3 2))))
 (let (($x413 (or $x436 $x16 $x16 $x332 $x275 $x275 $x275 $x275 $x407 $x407 $x478 $x407 $x407 $x407 $x407)))
 (= dst.invalid $x413)))))))))))))
(assert
 (let (($x400 (= dst.class (_ bv0 2))))
(let (($x292 (= src.class (_ bv0 2))))
(or src.invalid dst.invalid (and (distinct src.class dst.class) true) (and $x292 $x400 (and (distinct src.value dst.value) true))))))
(check-sat)
