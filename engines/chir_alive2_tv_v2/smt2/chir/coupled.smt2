; CHIR translation chir @_CN6corpus7coupledHll coupled
; class 0 return, 1 arithmetic, 2 overflow, 3 incomplete
(set-logic QF_BV)
; benchmark generated from python API
(set-info :status unknown)
(declare-fun src.class () (_ BitVec 2))
(declare-fun arg1 () (_ BitVec 64))
(declare-fun arg0 () (_ BitVec 64))
(declare-fun src.value () (_ BitVec 64))
(declare-fun src.invalid () Bool)
(declare-fun dst.class () (_ BitVec 2))
(declare-fun dst.value () (_ BitVec 64))
(declare-fun dst.invalid () Bool)
(assert
 (let ((?x513 (ite true (_ bv0 2) (_ bv3 2))))
 (= src.class ?x513)))
(assert
 (let ((?x307 (bvadd arg0 arg1)))
 (let ((?x526 (bvadd arg1 ?x307)))
 (let ((?x389 (bvadd ?x307 ?x526)))
 (let ((?x407 (bvadd ?x526 ?x389)))
 (let ((?x12 (bvxor ?x407 (bvadd ?x389 ?x407))))
 (let ((?x502 (ite true ?x12 (_ bv0 64))))
 (= src.value ?x502))))))))
(assert
 (= src.invalid (or (= src.class (_ bv3 2)))))
(assert
 (let ((?x513 (ite true (_ bv0 2) (_ bv3 2))))
 (= dst.class ?x513)))
(assert
 (let ((?x307 (bvadd arg0 arg1)))
 (let ((?x526 (bvadd arg1 ?x307)))
 (let ((?x389 (bvadd ?x307 ?x526)))
 (let ((?x407 (bvadd ?x526 ?x389)))
 (let ((?x12 (bvxor ?x407 (bvadd ?x389 ?x407))))
 (let ((?x502 (ite true ?x12 (_ bv0 64))))
 (= dst.value ?x502))))))))
(assert
 (= dst.invalid (or (= dst.class (_ bv3 2)))))
(assert
 (let (($x504 (= dst.class (_ bv0 2))))
(let (($x72 (= src.class (_ bv0 2))))
(or src.invalid dst.invalid (and (distinct src.class dst.class) true) (and $x72 $x504 (and (distinct src.value dst.value) true))))))
(check-sat)
