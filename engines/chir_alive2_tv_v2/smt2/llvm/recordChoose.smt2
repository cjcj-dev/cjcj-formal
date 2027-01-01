; CHIR translation llvm @_CN6corpus12recordChooseHRNY_6RecordEb recordChoose
; class 0 return, 1 arithmetic, 2 overflow, 3 incomplete
(set-logic QF_BV)
; benchmark generated from python API
(set-info :status unknown)
(declare-fun arg0.base () (_ BitVec 64))
(declare-fun arg1 () (_ BitVec 1))
(declare-fun src.class () (_ BitVec 2))
(declare-fun arg0.image () (_ BitVec 192))
(declare-fun src.value () (_ BitVec 64))
(declare-fun src.invalid () Bool)
(declare-fun dst.class () (_ BitVec 2))
(declare-fun dst.value () (_ BitVec 64))
(declare-fun dst.invalid () Bool)
(assert
 (and (distinct arg0.base (_ bv0 64)) true))
(assert
 (= (bvand arg0.base (_ bv7 64)) (_ bv0 64)))
(assert
 (bvule arg0.base (_ bv18446744073709551591 64)))
(assert
 (let (($x622 (= arg1 (_ bv1 1))))
 (let ((?x82 (ite $x622 (_ bv0 2) (ite (not $x622) (_ bv0 2) (_ bv3 2)))))
 (= src.class ?x82))))
(assert
 (let ((?x544 ((_ extract 127 64) arg0.image)))
 (let (($x622 (= arg1 (_ bv1 1))))
 (let ((?x681 (ite $x622 ?x544 (ite (not $x622) ((_ sign_extend 56) ((_ extract 7 0) arg0.image)) (_ bv0 64)))))
 (= src.value ?x681)))))
(assert
 (= src.invalid (or (= src.class (_ bv3 2)))))
(assert
 (let (($x622 (= arg1 (_ bv1 1))))
 (let ((?x82 (ite $x622 (_ bv0 2) (ite (not $x622) (_ bv0 2) (_ bv3 2)))))
 (= dst.class ?x82))))
(assert
 (let ((?x544 ((_ extract 127 64) arg0.image)))
 (let (($x622 (= arg1 (_ bv1 1))))
 (let ((?x681 (ite $x622 ?x544 (ite (not $x622) ((_ sign_extend 56) ((_ extract 7 0) arg0.image)) (_ bv0 64)))))
 (= dst.value ?x681)))))
(assert
 (let (($x622 (= arg1 (_ bv1 1))))
 (let (($x18 (and $x622 false)))
 (let (($x556 (and $x622 (and (distinct (bvand (bvadd arg0.base (_ bv8 64)) (_ bv0 64)) (_ bv0 64)) true))))
 (let (($x238 (not $x622)))
 (let (($x121 (and $x238 false)))
 (let (($x151 (and (distinct (bvand (bvadd arg0.base (_ bv0 64)) (_ bv0 64)) (_ bv0 64)) true)))
 (let (($x200 (and $x238 $x151)))
 (let (($x216 (= dst.class (_ bv3 2))))
 (let (($x453 (or $x216 $x121 $x200 $x121 $x121 $x121 $x121 $x18 $x556 $x18 $x18 $x18 $x18)))
 (= dst.invalid $x453)))))))))))
(assert
 (let (($x326 (= dst.class (_ bv0 2))))
(let (($x261 (= src.class (_ bv0 2))))
(or src.invalid dst.invalid (and (distinct src.class dst.class) true) (and $x261 $x326 (and (distinct src.value dst.value) true))))))
(check-sat)
