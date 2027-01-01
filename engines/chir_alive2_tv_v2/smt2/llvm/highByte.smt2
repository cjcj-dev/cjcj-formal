; CHIR translation llvm @_CN6corpus8highByteHj highByte
; class 0 return, 1 arithmetic, 2 overflow, 3 incomplete
(set-logic QF_BV)
; benchmark generated from python API
(set-info :status unknown)
(declare-fun src.class () (_ BitVec 2))
(declare-fun arg0 () (_ BitVec 32))
(declare-fun src.value () (_ BitVec 8))
(declare-fun src.invalid () Bool)
(declare-fun dst.class () (_ BitVec 2))
(declare-fun dst.value () (_ BitVec 8))
(declare-fun dst.invalid () Bool)
(assert
 (let (($x554 (and true (not (bvuge (_ bv24 64) (_ bv32 64))))))
 (let ((?x395 (ite $x554 (_ bv0 2) (ite (and true (bvuge (_ bv24 64) (_ bv32 64))) (_ bv1 2) (_ bv3 2)))))
 (= src.class ?x395))))
(assert
 (let ((?x53 ((_ extract 7 0) (bvxor (bvlshr arg0 ((_ extract 31 0) (_ bv24 64))) arg0))))
 (let (($x554 (and true (not (bvuge (_ bv24 64) (_ bv32 64))))))
 (let ((?x394 (ite $x554 ?x53 (_ bv0 8))))
 (= src.value ?x394)))))
(assert
 (= src.invalid (or (= src.class (_ bv3 2)))))
(assert
 (let ((?x10 (ite true (_ bv0 2) (_ bv3 2))))
 (= dst.class ?x10)))
(assert
 (let ((?x297 ((_ extract 7 0) (bvxor (bvlshr arg0 (_ bv24 32)) arg0))))
 (let ((?x660 (ite true ?x297 (_ bv0 8))))
 (= dst.value ?x660))))
(assert
 (let (($x637 (and true false)))
 (let (($x633 (and true (bvuge (_ bv24 32) (_ bv32 32)))))
 (let (($x71 (= dst.class (_ bv3 2))))
 (= dst.invalid (or $x71 $x633 $x637 $x637))))))
(assert
 (let (($x483 (= dst.class (_ bv0 2))))
(let (($x275 (= src.class (_ bv0 2))))
(or src.invalid dst.invalid (and (distinct src.class dst.class) true) (and $x275 $x483 (and (distinct src.value dst.value) true))))))
(check-sat)
