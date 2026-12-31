; Wave 32 wasm32-js llvm @_CN4wave7wordSumHrr wordSum
; class 0 return, 1 arithmetic, 2 overflow, 3 incomplete
(set-logic QF_UFBV)
; benchmark generated from python API
(set-info :status unknown)
(declare-fun src.class () (_ BitVec 2))
(declare-fun arg1 () (_ BitVec 32))
(declare-fun arg0 () (_ BitVec 32))
(declare-fun src.value () (_ BitVec 32))
(declare-fun src.invalid () Bool)
(declare-fun dst.class () (_ BitVec 2))
(declare-fun dst.value () (_ BitVec 32))
(declare-fun dst.invalid () Bool)
(assert
 (let ((?x555 (ite true (_ bv0 2) (_ bv3 2))))
 (= src.class ?x555)))
(assert
 (let ((?x811 (bvadd arg0 arg1)))
 (let ((?x92 (ite true ?x811 (_ bv0 32))))
 (= src.value ?x92))))
(assert
 (= src.invalid (or (= src.class (_ bv3 2)))))
(assert
 (let ((?x555 (ite true (_ bv0 2) (_ bv3 2))))
 (= dst.class ?x555)))
(assert
 (let ((?x811 (bvadd arg0 arg1)))
 (let ((?x92 (ite true ?x811 (_ bv0 32))))
 (= dst.value ?x92))))
(assert
 (let (($x255 (and true false)))
 (let (($x476 (= dst.class (_ bv3 2))))
 (= dst.invalid (or $x476 $x255 $x255 $x255 $x255)))))
(assert
 (let (($x528 (= dst.class (_ bv0 2))))
(let (($x1100 (= src.class (_ bv0 2))))
(or src.invalid dst.invalid (and (distinct src.class dst.class) true) (and $x1100 $x528 (and (distinct src.value dst.value) true))))))
(check-sat)
