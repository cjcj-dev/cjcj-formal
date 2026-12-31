; Wave 32 wasm32-js llvm @_CN4wave7wordLowHm wordLow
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
 (let ((?x528 (ite true (_ bv0 2) (_ bv3 2))))
 (= src.class ?x528)))
(assert
 (let ((?x531 ((_ extract 31 0) arg0)))
 (let ((?x1353 (ite true ?x531 (_ bv0 32))))
 (= src.value ?x1353))))
(assert
 (= src.invalid (or (= src.class (_ bv3 2)))))
(assert
 (let ((?x528 (ite true (_ bv0 2) (_ bv3 2))))
 (= dst.class ?x528)))
(assert
 (let ((?x531 ((_ extract 31 0) arg0)))
 (let ((?x1353 (ite true ?x531 (_ bv0 32))))
 (= dst.value ?x1353))))
(assert
 (let (($x255 (and true false)))
 (let (($x550 (= dst.class (_ bv3 2))))
 (= dst.invalid (or $x550 $x255 $x255 $x255 $x255)))))
(assert
 (let (($x617 (= dst.class (_ bv0 2))))
(let (($x1056 (= src.class (_ bv0 2))))
(or src.invalid dst.invalid (and (distinct src.class dst.class) true) (and $x1056 $x617 (and (distinct src.value dst.value) true))))))
(check-sat)
