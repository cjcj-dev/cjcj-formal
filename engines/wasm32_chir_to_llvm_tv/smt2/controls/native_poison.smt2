; Wave 32 wasm32-js llvm @_CN4wave7wordSumHrr native_poison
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
 (let ((?x1045 (ite true (_ bv0 2) (_ bv3 2))))
 (= src.class ?x1045)))
(assert
 (let ((?x811 (bvadd arg0 arg1)))
 (let ((?x1159 (ite true ?x811 (_ bv0 32))))
 (= src.value ?x1159))))
(assert
 (= src.invalid (or (= src.class (_ bv3 2)))))
(assert
 (let ((?x1045 (ite true (_ bv0 2) (_ bv3 2))))
 (= dst.class ?x1045)))
(assert
 (let ((?x811 (bvadd arg0 arg1)))
 (let ((?x1159 (ite true ?x811 (_ bv0 32))))
 (= dst.value ?x1159))))
(assert
 (let (($x255 (and true false)))
 (let ((?x517 (bvadd ((_ zero_extend 32) arg0) ((_ zero_extend 32) arg1))))
 (let (($x1061 (and true (and (distinct ?x517 ((_ zero_extend 32) ((_ extract 31 0) ?x517))) true))))
 (let (($x757 (= dst.class (_ bv3 2))))
 (= dst.invalid (or $x757 $x1061 $x255 $x255 $x255 $x255)))))))
(assert
 (let (($x1353 (= dst.class (_ bv0 2))))
 (let (($x724 (= src.class (_ bv0 2))))
 (or src.invalid dst.invalid (and (distinct src.class dst.class) true) (and $x724 $x1353 (and (distinct src.value dst.value) true))))))
(assert
 (not src.invalid))
(assert
 (and (distinct dst.class (_ bv3 2)) true))
(check-sat)
(get-model)
