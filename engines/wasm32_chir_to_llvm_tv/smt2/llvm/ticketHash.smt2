; Wasm translation wasm32-js llvm @_CN6corpus10ticketHashHRNY_6TicketE ticketHash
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
 (let ((?x491 (ite $x813 (_ bv0 2) (ite (and true (bvuge (_ bv32 64) (_ bv64 64))) (_ bv1 2) (_ bv3 2)))))
 (= src.class ?x491))))
(assert
 (let ((?x1039 ((_ extract 127 64) arg0.image)))
 (let ((?x106 (bvxor (bvxor ?x1039 (bvshl ((_ zero_extend 32) ((_ extract 31 0) arg0.image)) (_ bv32 64))) ((_ zero_extend 48) ((_ extract 143 128) arg0.image)))))
 (let (($x813 (and true (not (bvuge (_ bv32 64) (_ bv64 64))))))
 (let ((?x891 (ite $x813 ?x106 (_ bv0 64))))
 (= src.value ?x891))))))
(assert
 (= src.invalid (or (= src.class (_ bv3 2)))))
(assert
 (let ((?x632 (ite true (_ bv0 2) (_ bv3 2))))
 (= dst.class ?x632)))
(assert
 (let ((?x1039 ((_ extract 127 64) arg0.image)))
 (let ((?x106 (bvxor (bvxor ?x1039 (bvshl ((_ zero_extend 32) ((_ extract 31 0) arg0.image)) (_ bv32 64))) ((_ zero_extend 48) ((_ extract 143 128) arg0.image)))))
 (let ((?x496 (ite true ?x106 (_ bv0 64))))
 (= dst.value ?x496)))))
(assert
 (let (($x365 (and true false)))
 (let (($x476 (and true (and (distinct (bvand (bvadd arg0.base (_ bv16 32)) (_ bv0 32)) (_ bv0 32)) true))))
 (let (($x517 (and true (bvult (bvadd arg0.base (_ bv16 32)) arg0.base))))
 (let (($x688 (bvuge (_ bv32 64) (_ bv64 64))))
 (let (($x1606 (and true $x688)))
 (let (($x403 (and true (and (distinct (bvand (bvadd arg0.base (_ bv0 32)) (_ bv0 32)) (_ bv0 32)) true))))
 (let (($x745 (and true (bvult (bvadd arg0.base (_ bv0 32)) arg0.base))))
 (let (($x759 (and true (and (distinct (bvand (bvadd arg0.base (_ bv8 32)) (_ bv0 32)) (_ bv0 32)) true))))
 (let (($x88 (and true (bvult (bvadd arg0.base (_ bv8 32)) arg0.base))))
 (let (($x803 (= dst.class (_ bv3 2))))
 (let (($x735 (or $x803 $x365 $x365 $x365 $x88 $x759 $x365 $x365 $x365 $x745 $x403 $x1606 $x365 $x365 $x365 $x517 $x476 $x365 $x365 $x365 $x365)))
 (= dst.invalid $x735)))))))))))))
(assert
 (let (($x20 (= dst.class (_ bv0 2))))
(let (($x1076 (= src.class (_ bv0 2))))
(or src.invalid dst.invalid (and (distinct src.class dst.class) true) (and $x1076 $x20 (and (distinct src.value dst.value) true))))))
(check-sat)
