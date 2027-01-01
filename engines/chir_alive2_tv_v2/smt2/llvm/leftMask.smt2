; CHIR translation llvm @_CN6corpus8leftMaskHhj leftMask
; class 0 return, 1 arithmetic, 2 overflow, 3 incomplete
(set-logic QF_BV)
; benchmark generated from python API
(set-info :status unknown)
(declare-fun arg1 () (_ BitVec 32))
(declare-fun src.class () (_ BitVec 2))
(declare-fun arg0 () (_ BitVec 8))
(declare-fun src.value () (_ BitVec 8))
(declare-fun src.invalid () Bool)
(declare-fun dst.class () (_ BitVec 2))
(declare-fun dst.value () (_ BitVec 8))
(declare-fun dst.invalid () Bool)
(assert
 (let (($x301 (and true (not (bvuge (bvand arg1 (_ bv7 32)) (_ bv8 32))))))
 (let ((?x283 (ite $x301 (_ bv0 2) (ite (and true (bvuge (bvand arg1 (_ bv7 32)) (_ bv8 32))) (_ bv1 2) (_ bv3 2)))))
 (= src.class ?x283))))
(assert
 (let ((?x305 (bvand arg1 (_ bv7 32))))
 (let ((?x342 ((_ extract 7 0) ?x305)))
 (let ((?x417 (bvshl arg0 ?x342)))
 (let (($x301 (and true (not (bvuge ?x305 (_ bv8 32))))))
 (let ((?x526 (ite $x301 ?x417 (_ bv0 8))))
 (= src.value ?x526)))))))
(assert
 (= src.invalid (or (= src.class (_ bv3 2)))))
(assert
 (let ((?x484 (ite true (_ bv0 2) (_ bv3 2))))
 (= dst.class ?x484)))
(assert
 (let ((?x305 (bvand arg1 (_ bv7 32))))
 (let ((?x342 ((_ extract 7 0) ?x305)))
 (let ((?x417 (bvshl arg0 ?x342)))
 (let ((?x485 (ite true ?x417 (_ bv0 8))))
 (= dst.value ?x485))))))
(assert
 (let (($x637 (and true false)))
 (let (($x53 (and true (bvuge ((_ extract 7 0) (bvand arg1 (_ bv7 32))) (_ bv8 8)))))
 (let (($x679 (= dst.class (_ bv3 2))))
 (= dst.invalid (or $x679 $x53 $x637 $x637))))))
(assert
 (let (($x290 (= dst.class (_ bv0 2))))
(let (($x396 (= src.class (_ bv0 2))))
(or src.invalid dst.invalid (and (distinct src.class dst.class) true) (and $x396 $x290 (and (distinct src.value dst.value) true))))))
(check-sat)
