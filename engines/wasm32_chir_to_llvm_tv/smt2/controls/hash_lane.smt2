; Wasm translation wasm32-js llvm @_CN6corpus10ticketHashHRNY_6TicketE hash_lane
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
 (let (($x813 (and true (not (bvuge (_ bv32 64) (_ bv64 64))))))
 (let ((?x737 (ite $x813 (_ bv0 2) (ite (and true (bvuge (_ bv32 64) (_ bv64 64))) (_ bv1 2) (_ bv3 2)))))
 (= src.class ?x737))))
(assert
 (let ((?x764 ((_ extract 143 128) arg0.image)))
 (let ((?x1714 ((_ zero_extend 48) ?x764)))
 (let ((?x1039 ((_ extract 127 64) arg0.image)))
 (let ((?x106 (bvxor (bvxor ?x1039 (bvshl ((_ zero_extend 32) ((_ extract 31 0) arg0.image)) (_ bv32 64))) ?x1714)))
 (let (($x813 (and true (not (bvuge (_ bv32 64) (_ bv64 64))))))
 (let ((?x1085 (ite $x813 ?x106 (_ bv0 64))))
 (= src.value ?x1085))))))))
(assert
 (= src.invalid (or (= src.class (_ bv3 2)))))
(assert
 (let ((?x830 (ite true (_ bv0 2) (_ bv3 2))))
 (= dst.class ?x830)))
(assert
 (let ((?x764 ((_ extract 143 128) arg0.image)))
 (let ((?x1714 ((_ zero_extend 48) ?x764)))
 (let ((?x1039 ((_ extract 127 64) arg0.image)))
 (let ((?x541 (bvxor (bvxor ?x1039 (bvshl ((_ zero_extend 32) ((_ extract 31 0) arg0.image)) (_ bv31 64))) ?x1714)))
 (let ((?x1224 (ite true ?x541 (_ bv0 64))))
 (= dst.value ?x1224)))))))
(assert
 (let (($x365 (and true false)))
 (let (($x476 (and true (and (distinct (bvand (bvadd arg0.base (_ bv16 32)) (_ bv0 32)) (_ bv0 32)) true))))
 (let (($x517 (and true (bvult (bvadd arg0.base (_ bv16 32)) arg0.base))))
 (let (($x722 (and true (bvuge (_ bv31 64) (_ bv64 64)))))
 (let (($x403 (and true (and (distinct (bvand (bvadd arg0.base (_ bv0 32)) (_ bv0 32)) (_ bv0 32)) true))))
 (let (($x745 (and true (bvult (bvadd arg0.base (_ bv0 32)) arg0.base))))
 (let (($x759 (and true (and (distinct (bvand (bvadd arg0.base (_ bv8 32)) (_ bv0 32)) (_ bv0 32)) true))))
 (let (($x88 (and true (bvult (bvadd arg0.base (_ bv8 32)) arg0.base))))
 (let (($x641 (= dst.class (_ bv3 2))))
 (let (($x98 (or $x641 $x365 $x365 $x365 $x88 $x759 $x365 $x365 $x365 $x745 $x403 $x722 $x365 $x365 $x365 $x517 $x476 $x365 $x365 $x365 $x365)))
 (= dst.invalid $x98))))))))))))
(assert
 (let (($x766 (= dst.class (_ bv0 2))))
 (let (($x988 (= src.class (_ bv0 2))))
 (or src.invalid dst.invalid (and (distinct src.class dst.class) true) (and $x988 $x766 (and (distinct src.value dst.value) true))))))
(assert
 (not src.invalid))
(assert
 (and (distinct dst.class (_ bv3 2)) true))
(check-sat)
(get-model)
