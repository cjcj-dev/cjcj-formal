; Wasm translation wasm32-js llvm @_CN6corpus11ticketFlagsHRNY_6TicketE ticketFlags
; class 0 return, 1 arithmetic, 2 overflow, 3 incomplete
(set-logic QF_UFBV)
; benchmark generated from python API
(set-info :status unknown)
(declare-fun arg0.base () (_ BitVec 32))
(declare-fun src.class () (_ BitVec 2))
(declare-fun arg0.image () (_ BitVec 192))
(declare-fun src.value () (_ BitVec 16))
(declare-fun src.invalid () Bool)
(declare-fun dst.class () (_ BitVec 2))
(declare-fun dst.value () (_ BitVec 16))
(declare-fun dst.invalid () Bool)
(assert
 (and (distinct arg0.base (_ bv0 32)) true))
(assert
 (= (bvand arg0.base (_ bv7 32)) (_ bv0 32)))
(assert
 (bvule arg0.base (_ bv4294967272 32)))
(assert
 (let ((?x431 (ite true (_ bv0 2) (_ bv3 2))))
 (= src.class ?x431)))
(assert
 (let ((?x764 ((_ extract 143 128) arg0.image)))
 (let ((?x1714 (ite true ?x764 (_ bv0 16))))
 (= src.value ?x1714))))
(assert
 (= src.invalid (or (= src.class (_ bv3 2)))))
(assert
 (let ((?x431 (ite true (_ bv0 2) (_ bv3 2))))
 (= dst.class ?x431)))
(assert
 (let ((?x764 ((_ extract 143 128) arg0.image)))
 (let ((?x1714 (ite true ?x764 (_ bv0 16))))
 (= dst.value ?x1714))))
(assert
 (let (($x365 (and true false)))
 (let (($x476 (and true (and (distinct (bvand (bvadd arg0.base (_ bv16 32)) (_ bv0 32)) (_ bv0 32)) true))))
 (let (($x517 (and true (bvult (bvadd arg0.base (_ bv16 32)) arg0.base))))
 (let (($x688 (= dst.class (_ bv3 2))))
 (= dst.invalid (or $x688 $x365 $x365 $x365 $x517 $x476 $x365 $x365 $x365 $x365)))))))
(assert
 (let (($x745 (= dst.class (_ bv0 2))))
(let (($x766 (= src.class (_ bv0 2))))
(or src.invalid dst.invalid (and (distinct src.class dst.class) true) (and $x766 $x745 (and (distinct src.value dst.value) true))))))
(check-sat)
