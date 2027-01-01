; CHIR translation llvm @_CN6corpus10signExtendHj signExtend
; class 0 return, 1 arithmetic, 2 overflow, 3 incomplete
(set-logic QF_BV)
; benchmark generated from python API
(set-info :status unknown)
(declare-fun src.class () (_ BitVec 2))
(declare-fun arg0 () (_ BitVec 32))
(declare-fun src.value () (_ BitVec 64))
(declare-fun src.invalid () Bool)
(declare-fun dst.class () (_ BitVec 2))
(declare-fun dst.value () (_ BitVec 64))
(declare-fun dst.invalid () Bool)
(assert
 (let ((?x332 (ite true (_ bv0 2) (_ bv3 2))))
 (= src.class ?x332)))
(assert
 (let ((?x552 ((_ sign_extend 56) ((_ extract 7 0) (bvand arg0 (_ bv255 32))))))
 (let ((?x302 (ite true ?x552 (_ bv0 64))))
 (= src.value ?x302))))
(assert
 (= src.invalid (or (= src.class (_ bv3 2)))))
(assert
 (let ((?x332 (ite true (_ bv0 2) (_ bv3 2))))
 (= dst.class ?x332)))
(assert
 (let ((?x552 ((_ sign_extend 56) ((_ extract 7 0) (bvand arg0 (_ bv255 32))))))
 (let ((?x302 (ite true ?x552 (_ bv0 64))))
 (= dst.value ?x302))))
(assert
 (= dst.invalid (or (= dst.class (_ bv3 2)) (and true false) (and true false))))
(assert
 (let (($x313 (= dst.class (_ bv0 2))))
(let (($x18 (= src.class (_ bv0 2))))
(or src.invalid dst.invalid (and (distinct src.class dst.class) true) (and $x18 $x313 (and (distinct src.value dst.value) true))))))
(check-sat)
