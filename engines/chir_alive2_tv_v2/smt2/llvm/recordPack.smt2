; CHIR translation llvm @_CN6corpus10recordPackHRNY_6RecordE recordPack
; class 0 return, 1 arithmetic, 2 overflow, 3 incomplete
(set-logic QF_BV)
; benchmark generated from python API
(set-info :status unknown)
(declare-fun arg0.base () (_ BitVec 64))
(declare-fun src.class () (_ BitVec 2))
(declare-fun arg0.image () (_ BitVec 192))
(declare-fun src.value () (_ BitVec 32))
(declare-fun src.invalid () Bool)
(declare-fun dst.class () (_ BitVec 2))
(declare-fun dst.value () (_ BitVec 32))
(declare-fun dst.invalid () Bool)
(assert
 (and (distinct arg0.base (_ bv0 64)) true))
(assert
 (= (bvand arg0.base (_ bv7 64)) (_ bv0 64)))
(assert
 (bvule arg0.base (_ bv18446744073709551591 64)))
(assert
 (let (($x144 (and true (not (bvuge (_ bv16 64) (_ bv32 64))))))
 (let ((?x227 (ite $x144 (_ bv0 2) (ite (and true (bvuge (_ bv16 64) (_ bv32 64))) (_ bv1 2) (_ bv3 2)))))
 (= src.class ?x227))))
(assert
 (let ((?x543 ((_ extract 143 128) arg0.image)))
 (let ((?x263 ((_ sign_extend 16) ?x543)))
 (let ((?x392 (bvor (bvshl ((_ sign_extend 24) ((_ extract 7 0) arg0.image)) ((_ extract 31 0) (_ bv16 64))) ?x263)))
 (let (($x144 (and true (not (bvuge (_ bv16 64) (_ bv32 64))))))
 (let ((?x118 (ite $x144 ?x392 (_ bv0 32))))
 (= src.value ?x118)))))))
(assert
 (= src.invalid (or (= src.class (_ bv3 2)))))
(assert
 (let ((?x261 (ite true (_ bv0 2) (_ bv3 2))))
 (= dst.class ?x261)))
(assert
 (let ((?x543 ((_ extract 143 128) arg0.image)))
 (let ((?x263 ((_ sign_extend 16) ?x543)))
 (let ((?x110 (bvor (bvshl ((_ sign_extend 24) ((_ extract 7 0) arg0.image)) (_ bv16 32)) ?x263)))
 (let ((?x484 (ite true ?x110 (_ bv0 32))))
 (= dst.value ?x484))))))
(assert
 (let (($x290 (and true false)))
 (let (($x248 (and true (and (distinct (bvand (bvadd arg0.base (_ bv16 64)) (_ bv0 64)) (_ bv0 64)) true))))
 (let (($x226 (and true (bvuge (_ bv16 32) (_ bv32 32)))))
 (let (($x151 (and (distinct (bvand (bvadd arg0.base (_ bv0 64)) (_ bv0 64)) (_ bv0 64)) true)))
 (let (($x153 (and true $x151)))
 (let (($x437 (= dst.class (_ bv3 2))))
 (= dst.invalid (or $x437 $x290 $x153 $x226 $x290 $x248 $x290 $x290)))))))))
(assert
 (let (($x326 (= dst.class (_ bv0 2))))
(let (($x228 (= src.class (_ bv0 2))))
(or src.invalid dst.invalid (and (distinct src.class dst.class) true) (and $x228 $x326 (and (distinct src.value dst.value) true))))))
(check-sat)
