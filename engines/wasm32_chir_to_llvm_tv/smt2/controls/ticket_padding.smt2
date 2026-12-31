; Wave 32 wasm32-js llvm @_CN4wave11ticketFlagsHRNY_6TicketE ticket_padding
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
 (let ((?x624 (ite true (_ bv0 2) (_ bv3 2))))
 (= src.class ?x624)))
(assert
 (let ((?x613 ((_ extract 143 128) arg0.image)))
 (let ((?x769 (ite true ?x613 (_ bv0 16))))
 (= src.value ?x769))))
(assert
 (= src.invalid (or (= src.class (_ bv3 2)))))
(assert
 (let ((?x624 (ite true (_ bv0 2) (_ bv3 2))))
 (= dst.class ?x624)))
(assert
 (let ((?x655 ((_ extract 79 64) arg0.image)))
 (let ((?x1023 (ite true ?x655 (_ bv0 16))))
 (= dst.value ?x1023))))
(assert
 (let (($x365 (and true false)))
 (let (($x760 (and true (and (distinct (bvand (bvadd arg0.base (_ bv8 32)) (_ bv0 32)) (_ bv0 32)) true))))
 (let (($x334 (and true (bvult (bvadd arg0.base (_ bv8 32)) arg0.base))))
 (let (($x617 (= dst.class (_ bv3 2))))
 (= dst.invalid (or $x617 $x365 $x365 $x365 $x334 $x760 $x365 $x365 $x365 $x365)))))))
(assert
 (let (($x1085 (= dst.class (_ bv0 2))))
 (let (($x1087 (= src.class (_ bv0 2))))
 (or src.invalid dst.invalid (and (distinct src.class dst.class) true) (and $x1087 $x1085 (and (distinct src.value dst.value) true))))))
(assert
 (not src.invalid))
(assert
 (and (distinct dst.class (_ bv3 2)) true))
(check-sat)
(get-model)
