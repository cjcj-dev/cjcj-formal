; Wasm translation wasm32-js llvm @_CN6corpus7wordLowHm wordLow
; class 0 return, 1 arithmetic, 2 overflow, 3 incomplete
(set-logic QF_UFBV)
; benchmark generated from python API
(set-info :status unknown)
(declare-fun src.class () (_ BitVec 2))
(declare-fun arg0 () (_ BitVec 64))
(declare-fun src.value () (_ BitVec 32))
(declare-fun src.invalid () Bool)
(declare-fun dst.class () (_ BitVec 2))
(declare-fun dst.value () (_ BitVec 32))
(declare-fun dst.invalid () Bool)
(assert
 (let ((?x97 (ite true (_ bv0 2) (_ bv3 2))))
 (= src.class ?x97)))
(assert
 (let ((?x531 ((_ extract 31 0) arg0)))
 (let ((?x782 (ite true ?x531 (_ bv0 32))))
 (= src.value ?x782))))
(assert
 (= src.invalid (or (= src.class (_ bv3 2)))))
(assert
 (let ((?x97 (ite true (_ bv0 2) (_ bv3 2))))
 (= dst.class ?x97)))
(assert
 (let ((?x531 ((_ extract 31 0) arg0)))
 (let ((?x782 (ite true ?x531 (_ bv0 32))))
 (= dst.value ?x782))))
(assert
 (let (($x795 (and true false)))
 (let (($x292 (= dst.class (_ bv3 2))))
 (= dst.invalid (or $x292 $x795 $x795 $x795 $x795)))))
(assert
 (let (($x988 (= dst.class (_ bv0 2))))
(let (($x304 (= src.class (_ bv0 2))))
(or src.invalid dst.invalid (and (distinct src.class dst.class) true) (and $x304 $x988 (and (distinct src.value dst.value) true))))))
(check-sat)
