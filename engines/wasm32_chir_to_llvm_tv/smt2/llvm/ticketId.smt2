; Wasm translation wasm32-js llvm @_CN6corpus8ticketIdHRNY_6TicketE ticketId
; class 0 return, 1 arithmetic, 2 overflow, 3 incomplete
(set-logic QF_UFBV)
; benchmark generated from python API
(set-info :status unknown)
(declare-fun arg0.base () (_ BitVec 32))
(declare-fun src.class () (_ BitVec 2))
(declare-fun arg0.image () (_ BitVec 192))
(declare-fun src.value () (_ BitVec 32))
(declare-fun src.invalid () Bool)
(declare-fun dst.class () (_ BitVec 2))
(declare-fun dst.value () (_ BitVec 32))
(declare-fun dst.invalid () Bool)
(assert
 (and (distinct arg0.base (_ bv0 32)) true))
(assert
 (= (bvand arg0.base (_ bv7 32)) (_ bv0 32)))
(assert
 (bvule arg0.base (_ bv4294967272 32)))
(assert
 (let ((?x483 (ite true (_ bv0 2) (_ bv3 2))))
 (= src.class ?x483)))
(assert
 (let ((?x1006 ((_ extract 31 0) arg0.image)))
 (let ((?x412 (ite true ?x1006 (_ bv0 32))))
 (= src.value ?x412))))
(assert
 (= src.invalid (or (= src.class (_ bv3 2)))))
(assert
 (let ((?x483 (ite true (_ bv0 2) (_ bv3 2))))
 (= dst.class ?x483)))
(assert
 (let ((?x1006 ((_ extract 31 0) arg0.image)))
 (let ((?x412 (ite true ?x1006 (_ bv0 32))))
 (= dst.value ?x412))))
(assert
 (let (($x365 (and true false)))
 (let (($x403 (and true (and (distinct (bvand (bvadd arg0.base (_ bv0 32)) (_ bv0 32)) (_ bv0 32)) true))))
 (let (($x745 (and true (bvult (bvadd arg0.base (_ bv0 32)) arg0.base))))
 (let (($x1291 (= dst.class (_ bv3 2))))
 (= dst.invalid (or $x1291 $x365 $x365 $x365 $x745 $x403 $x365 $x365 $x365 $x365)))))))
(assert
 (let (($x784 (= dst.class (_ bv0 2))))
(let (($x692 (= src.class (_ bv0 2))))
(or src.invalid dst.invalid (and (distinct src.class dst.class) true) (and $x692 $x784 (and (distinct src.value dst.value) true))))))
(check-sat)
