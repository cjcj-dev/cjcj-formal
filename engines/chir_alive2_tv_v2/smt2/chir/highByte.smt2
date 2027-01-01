; CHIR translation chir @_CN6corpus8highByteHj highByte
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
 (let ((?x669 (ite $x554 (_ bv0 2) (ite (and true (bvuge (_ bv24 64) (_ bv32 64))) (_ bv1 2) (_ bv3 2)))))
 (= src.class ?x669))))
(assert
 (let ((?x53 ((_ extract 7 0) (bvxor (bvlshr arg0 ((_ extract 31 0) (_ bv24 64))) arg0))))
 (let (($x554 (and true (not (bvuge (_ bv24 64) (_ bv32 64))))))
 (let ((?x463 (ite $x554 ?x53 (_ bv0 8))))
 (= src.value ?x463)))))
(assert
 (= src.invalid (or (= src.class (_ bv3 2)))))
(assert
 (let (($x554 (and true (not (bvuge (_ bv24 64) (_ bv32 64))))))
 (let ((?x669 (ite $x554 (_ bv0 2) (ite (and true (bvuge (_ bv24 64) (_ bv32 64))) (_ bv1 2) (_ bv3 2)))))
 (= dst.class ?x669))))
(assert
 (let ((?x53 ((_ extract 7 0) (bvxor (bvlshr arg0 ((_ extract 31 0) (_ bv24 64))) arg0))))
 (let (($x554 (and true (not (bvuge (_ bv24 64) (_ bv32 64))))))
 (let ((?x463 (ite $x554 ?x53 (_ bv0 8))))
 (= dst.value ?x463)))))
(assert
 (= dst.invalid (or (= dst.class (_ bv3 2)))))
(assert
 (let (($x417 (= dst.class (_ bv0 2))))
(let (($x396 (= src.class (_ bv0 2))))
(or src.invalid dst.invalid (and (distinct src.class dst.class) true) (and $x396 $x417 (and (distinct src.value dst.value) true))))))
(check-sat)
