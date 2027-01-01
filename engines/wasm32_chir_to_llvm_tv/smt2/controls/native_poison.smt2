; Wasm translation wasm32-js llvm @_CN6corpus7wordSumHrr native_poison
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
 (let ((?x292 (ite true (_ bv0 2) (_ bv3 2))))
 (= src.class ?x292)))
(assert
 (let ((?x769 (bvadd arg0 arg1)))
 (let ((?x721 (ite true ?x769 (_ bv0 32))))
 (= src.value ?x721))))
(assert
 (= src.invalid (or (= src.class (_ bv3 2)))))
(assert
 (let ((?x292 (ite true (_ bv0 2) (_ bv3 2))))
 (= dst.class ?x292)))
(assert
 (let ((?x769 (bvadd arg0 arg1)))
 (let ((?x721 (ite true ?x769 (_ bv0 32))))
 (= dst.value ?x721))))
(assert
 (let (($x795 (and true false)))
 (let ((?x1059 (bvadd ((_ zero_extend 32) arg0) ((_ zero_extend 32) arg1))))
 (let (($x1146 (and true (and (distinct ?x1059 ((_ zero_extend 32) ((_ extract 31 0) ?x1059))) true))))
 (let (($x415 (= dst.class (_ bv3 2))))
 (= dst.invalid (or $x415 $x1146 $x795 $x795 $x795 $x795)))))))
(assert
 (let (($x555 (= dst.class (_ bv0 2))))
 (let (($x1714 (= src.class (_ bv0 2))))
 (or src.invalid dst.invalid (and (distinct src.class dst.class) true) (and $x1714 $x555 (and (distinct src.value dst.value) true))))))
(assert
 (not src.invalid))
(assert
 (and (distinct dst.class (_ bv3 2)) true))
(check-sat)
(get-model)
