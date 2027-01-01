; CHIR translation llvm @_CN6corpus8tupleMixHT1_iT1_siEE tuple_offset
; class 0 return, 1 arithmetic, 2 overflow, 3 incomplete
(set-logic QF_BV)
; benchmark generated from python API
(set-info :status unknown)
(declare-fun arg0.base () (_ BitVec 64))
(declare-fun src.class () (_ BitVec 2))
(declare-fun arg0.image () (_ BitVec 96))
(declare-fun src.value () (_ BitVec 32))
(declare-fun src.invalid () Bool)
(declare-fun dst.class () (_ BitVec 2))
(declare-fun dst.value () (_ BitVec 32))
(declare-fun dst.invalid () Bool)
(assert
 (and (distinct arg0.base (_ bv0 64)) true))
(assert
 (= (bvand arg0.base (_ bv3 64)) (_ bv0 64)))
(assert
 (bvule arg0.base (_ bv18446744073709551603 64)))
(assert
 (let ((?x326 (ite true (_ bv0 2) (_ bv3 2))))
 (= src.class ?x326)))
(assert
 (let ((?x701 ((_ extract 95 64) arg0.image)))
 (let ((?x915 ((_ extract 31 0) arg0.image)))
 (let ((?x770 (bvxor ?x915 ?x701)))
 (let ((?x869 (ite true ?x770 (_ bv0 32))))
 (= src.value ?x869))))))
(assert
 (= src.invalid (or (= src.class (_ bv3 2)))))
(assert
 (let ((?x326 (ite true (_ bv0 2) (_ bv3 2))))
 (= dst.class ?x326)))
(assert
 (let ((?x471 ((_ extract 63 32) arg0.image)))
 (let ((?x915 ((_ extract 31 0) arg0.image)))
 (let ((?x253 (bvxor ?x915 ?x471)))
 (let ((?x570 (ite true ?x253 (_ bv0 32))))
 (= dst.value ?x570))))))
(assert
 (let (($x494 (and true false)))
 (let (($x587 (and true (and (distinct (bvand (bvadd arg0.base (_ bv4 64)) (_ bv0 64)) (_ bv0 64)) true))))
 (let (($x361 (and true (and (distinct (bvand (bvadd arg0.base (_ bv0 64)) (_ bv0 64)) (_ bv0 64)) true))))
 (let (($x724 (= dst.class (_ bv3 2))))
 (= dst.invalid (or $x724 $x494 $x361 $x494 $x494 $x587 $x494 $x494)))))))
(assert
 (let (($x598 (= dst.class (_ bv0 2))))
 (let (($x694 (= src.class (_ bv0 2))))
 (or src.invalid dst.invalid (and (distinct src.class dst.class) true) (and $x694 $x598 (and (distinct src.value dst.value) true))))))
(assert
 (not src.invalid))
(assert
 (and (distinct dst.class (_ bv3 2)) true))
(check-sat)
(get-model)
