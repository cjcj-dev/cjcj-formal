; CHIR translation llvm @_CN6corpus6lowBitHi lowBit
; class 0 return, 1 arithmetic, 2 overflow, 3 incomplete
(set-logic QF_BV)
; benchmark generated from python API
(set-info :status unknown)
(declare-fun src.class () (_ BitVec 2))
(declare-fun arg0 () (_ BitVec 32))
(declare-fun src.value () (_ BitVec 32))
(declare-fun src.invalid () Bool)
(declare-fun dst.class () (_ BitVec 2))
(declare-fun dst.value () (_ BitVec 32))
(declare-fun dst.invalid () Bool)
(assert
 (let ((?x396 (ite true (_ bv0 2) (_ bv3 2))))
 (= src.class ?x396)))
(assert
 (let ((?x475 (bvand arg0 (bvneg arg0))))
 (let ((?x495 (ite true ?x475 (_ bv0 32))))
 (= src.value ?x495))))
(assert
 (= src.invalid (or (= src.class (_ bv3 2)))))
(assert
 (let ((?x396 (ite true (_ bv0 2) (_ bv3 2))))
 (= dst.class ?x396)))
(assert
 (let ((?x626 (bvand arg0 (bvsub (_ bv0 32) arg0))))
 (let ((?x571 (ite true ?x626 (_ bv0 32))))
 (= dst.value ?x571))))
(assert
 (= dst.invalid (or (= dst.class (_ bv3 2)) (and true false) (and true false))))
(assert
 (let (($x37 (= dst.class (_ bv0 2))))
(let (($x494 (= src.class (_ bv0 2))))
(or src.invalid dst.invalid (and (distinct src.class dst.class) true) (and $x494 $x37 (and (distinct src.value dst.value) true))))))
(check-sat)
