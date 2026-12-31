; Wave 32 wasm32-js llvm @_CN4wave10ticketHashHRNY_6TicketE hash_lane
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
 (let ((?x1101 (ite $x767 (_ bv0 2) (ite (and true (bvuge (_ bv32 64) (_ bv64 64))) (_ bv1 2) (_ bv3 2)))))
 (= src.class ?x1101))))
(assert
 (let ((?x613 ((_ extract 143 128) arg0.image)))
 (let ((?x786 ((_ zero_extend 48) ?x613)))
 (let ((?x594 ((_ extract 127 64) arg0.image)))
 (let ((?x996 (bvxor (bvxor ?x594 (bvshl ((_ zero_extend 32) ((_ extract 31 0) arg0.image)) (_ bv32 64))) ?x786)))
 (let (($x767 (and true (not (bvuge (_ bv32 64) (_ bv64 64))))))
 (let ((?x1090 (ite $x767 ?x996 (_ bv0 64))))
 (= src.value ?x1090))))))))
(assert
 (= src.invalid (or (= src.class (_ bv3 2)))))
(assert
 (let ((?x704 (ite true (_ bv0 2) (_ bv3 2))))
 (= dst.class ?x704)))
(assert
 (let ((?x613 ((_ extract 143 128) arg0.image)))
 (let ((?x786 ((_ zero_extend 48) ?x613)))
 (let ((?x594 ((_ extract 127 64) arg0.image)))
 (let ((?x541 (bvxor (bvxor ?x594 (bvshl ((_ zero_extend 32) ((_ extract 31 0) arg0.image)) (_ bv31 64))) ?x786)))
 (let ((?x1091 (ite true ?x541 (_ bv0 64))))
 (= dst.value ?x1091)))))))
(assert
 (let (($x365 (and true false)))
 (let (($x476 (and true (and (distinct (bvand (bvadd arg0.base (_ bv16 32)) (_ bv0 32)) (_ bv0 32)) true))))
 (let (($x517 (and true (bvult (bvadd arg0.base (_ bv16 32)) arg0.base))))
 (let (($x720 (and true (bvuge (_ bv31 64) (_ bv64 64)))))
 (let (($x597 (and true (and (distinct (bvand (bvadd arg0.base (_ bv0 32)) (_ bv0 32)) (_ bv0 32)) true))))
 (let (($x638 (and true (bvult (bvadd arg0.base (_ bv0 32)) arg0.base))))
 (let (($x760 (and true (and (distinct (bvand (bvadd arg0.base (_ bv8 32)) (_ bv0 32)) (_ bv0 32)) true))))
 (let (($x334 (and true (bvult (bvadd arg0.base (_ bv8 32)) arg0.base))))
 (let (($x641 (= dst.class (_ bv3 2))))
 (let (($x98 (or $x641 $x365 $x365 $x365 $x334 $x760 $x365 $x365 $x365 $x638 $x597 $x720 $x365 $x365 $x365 $x517 $x476 $x365 $x365 $x365 $x365)))
 (= dst.invalid $x98))))))))))))
(assert
 (let (($x908 (= dst.class (_ bv0 2))))
 (let (($x988 (= src.class (_ bv0 2))))
 (or src.invalid dst.invalid (and (distinct src.class dst.class) true) (and $x988 $x908 (and (distinct src.value dst.value) true))))))
(assert
 (not src.invalid))
(assert
 (and (distinct dst.class (_ bv3 2)) true))
(check-sat)
(get-model)
