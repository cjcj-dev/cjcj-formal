; Wasm translation wasm32-js llvm @_CN6corpus8sameLaneHRNY_6TicketEY2_ sameLane
; class 0 return, 1 arithmetic, 2 overflow, 3 incomplete
(set-logic QF_UFBV)
; benchmark generated from python API
(set-info :status unknown)
(declare-fun arg0.base () (_ BitVec 32))
(declare-fun arg1.base () (_ BitVec 32))
(declare-fun src.class () (_ BitVec 2))
(declare-fun arg1.image () (_ BitVec 192))
(declare-fun arg0.image () (_ BitVec 192))
(declare-fun src.value () (_ BitVec 1))
(declare-fun src.invalid () Bool)
(declare-fun dst.class () (_ BitVec 2))
(declare-fun dst.value () (_ BitVec 1))
(declare-fun dst.invalid () Bool)
(assert
 (and (distinct arg0.base (_ bv0 32)) true))
(assert
 (= (bvand arg0.base (_ bv7 32)) (_ bv0 32)))
(assert
 (bvule arg0.base (_ bv4294967272 32)))
(assert
 (let (($x304 (bvult arg0.base arg1.base)))
 (let (($x406 (bvule arg1.base arg0.base)))
 (or (and $x406 (bvuge (bvsub arg0.base arg1.base) (_ bv24 32))) (and $x304 (bvuge (bvsub arg1.base arg0.base) (_ bv24 32)))))))
(assert
 (and (distinct arg1.base (_ bv0 32)) true))
(assert
 (= (bvand arg1.base (_ bv7 32)) (_ bv0 32)))
(assert
 (bvule arg1.base (_ bv4294967272 32)))
(assert
 (let ((?x1065 (ite true (_ bv0 2) (_ bv3 2))))
 (= src.class ?x1065)))
(assert
 (let ((?x376 (ite (= ((_ extract 31 0) arg0.image) ((_ extract 31 0) arg1.image)) (_ bv1 1) (_ bv0 1))))
 (let ((?x1068 (ite true ?x376 (_ bv0 1))))
 (= src.value ?x1068))))
(assert
 (= src.invalid (or (= src.class (_ bv3 2)))))
(assert
 (let ((?x1065 (ite true (_ bv0 2) (_ bv3 2))))
 (= dst.class ?x1065)))
(assert
 (let ((?x376 (ite (= ((_ extract 31 0) arg0.image) ((_ extract 31 0) arg1.image)) (_ bv1 1) (_ bv0 1))))
 (let ((?x1068 (ite true ?x376 (_ bv0 1))))
 (= dst.value ?x1068))))
(assert
 (let (($x101 (and true false)))
 (let (($x1079 (and (distinct (bvand (bvadd arg1.base (_ bv0 32)) (_ bv0 32)) (_ bv0 32)) true)))
 (let (($x1122 (and true $x1079)))
 (let (($x1096 (and true (bvult (bvadd arg1.base (_ bv0 32)) arg1.base))))
 (let (($x1066 (and (distinct (bvand (bvadd arg0.base (_ bv0 32)) (_ bv0 32)) (_ bv0 32)) true)))
 (let (($x407 (and true $x1066)))
 (let (($x1124 (and true (bvult (bvadd arg0.base (_ bv0 32)) arg0.base))))
 (let (($x1126 (= dst.class (_ bv3 2))))
 (let (($x1105 (or $x1126 $x101 $x101 $x101 $x1124 $x407 $x101 $x101 $x101 $x1096 $x1122 $x101 $x101 $x101 $x101)))
 (= dst.invalid $x1105)))))))))))
(assert
 (let (($x1111 (= dst.class (_ bv0 2))))
(let (($x1080 (= src.class (_ bv0 2))))
(or src.invalid dst.invalid (and (distinct src.class dst.class) true) (and $x1080 $x1111 (and (distinct src.value dst.value) true))))))
(check-sat)
