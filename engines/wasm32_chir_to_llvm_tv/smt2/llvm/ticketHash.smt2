; Wave 32 wasm32-js llvm @_CN4wave10ticketHashHRNY_6TicketE ticketHash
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
 (let (($x767 (and true (not (bvuge (_ bv32 64) (_ bv64 64))))))
 (let ((?x1168 (ite $x767 (_ bv0 2) (ite (and true (bvuge (_ bv32 64) (_ bv64 64))) (_ bv1 2) (_ bv3 2)))))
 (= src.class ?x1168))))
(assert
 (let ((?x594 ((_ extract 127 64) arg0.image)))
 (let ((?x996 (bvxor (bvxor ?x594 (bvshl ((_ zero_extend 32) ((_ extract 31 0) arg0.image)) (_ bv32 64))) ((_ zero_extend 48) ((_ extract 143 128) arg0.image)))))
 (let (($x767 (and true (not (bvuge (_ bv32 64) (_ bv64 64))))))
 (let ((?x769 (ite $x767 ?x996 (_ bv0 64))))
 (= src.value ?x769))))))
(assert
 (= src.invalid (or (= src.class (_ bv3 2)))))
(assert
 (let ((?x1606 (ite true (_ bv0 2) (_ bv3 2))))
 (= dst.class ?x1606)))
(assert
 (let ((?x594 ((_ extract 127 64) arg0.image)))
 (let ((?x996 (bvxor (bvxor ?x594 (bvshl ((_ zero_extend 32) ((_ extract 31 0) arg0.image)) (_ bv32 64))) ((_ zero_extend 48) ((_ extract 143 128) arg0.image)))))
 (let ((?x431 (ite true ?x996 (_ bv0 64))))
 (= dst.value ?x431)))))
(assert
 (let (($x365 (and true false)))
 (let (($x476 (and true (and (distinct (bvand (bvadd arg0.base (_ bv16 32)) (_ bv0 32)) (_ bv0 32)) true))))
 (let (($x517 (and true (bvult (bvadd arg0.base (_ bv16 32)) arg0.base))))
 (let (($x632 (bvuge (_ bv32 64) (_ bv64 64))))
 (let (($x1110 (and true $x632)))
 (let (($x597 (and true (and (distinct (bvand (bvadd arg0.base (_ bv0 32)) (_ bv0 32)) (_ bv0 32)) true))))
 (let (($x638 (and true (bvult (bvadd arg0.base (_ bv0 32)) arg0.base))))
 (let (($x760 (and true (and (distinct (bvand (bvadd arg0.base (_ bv8 32)) (_ bv0 32)) (_ bv0 32)) true))))
 (let (($x334 (and true (bvult (bvadd arg0.base (_ bv8 32)) arg0.base))))
 (let (($x361 (= dst.class (_ bv3 2))))
 (let (($x1083 (or $x361 $x365 $x365 $x365 $x334 $x760 $x365 $x365 $x365 $x638 $x597 $x1110 $x365 $x365 $x365 $x517 $x476 $x365 $x365 $x365 $x365)))
 (= dst.invalid $x1083)))))))))))))
(assert
 (let (($x701 (= dst.class (_ bv0 2))))
(let (($x1927 (= src.class (_ bv0 2))))
(or src.invalid dst.invalid (and (distinct src.class dst.class) true) (and $x1927 $x701 (and (distinct src.value dst.value) true))))))
(check-sat)
