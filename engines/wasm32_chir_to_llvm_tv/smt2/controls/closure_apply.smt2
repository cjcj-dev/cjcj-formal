; Wave 32 wasm32-js llvm @_CN4wave5twiceHll closure_apply
; class 0 return, 1 arithmetic, 2 overflow, 3 incomplete
(set-logic QF_UFBV)
; benchmark generated from python API
(set-info :status unknown)
(declare-fun src.class () (_ BitVec 2))
(declare-fun arg1 () (_ BitVec 64))
(declare-fun arg0 () (_ BitVec 64))
(declare-fun src.value () (_ BitVec 64))
(declare-fun src.invalid () Bool)
(declare-fun dst.class () (_ BitVec 2))
(declare-fun dst.value () (_ BitVec 64))
(declare-fun dst.invalid () Bool)
(assert
 (let ((?x490 (ite true (_ bv0 2) (_ bv3 2))))
 (= src.class ?x490)))
(assert
 (let ((?x1085 (bvadd (bvmul (bvadd (bvmul arg0 (_ bv3 64)) arg1) (_ bv3 64)) arg1)))
 (let ((?x152 (ite true ?x1085 (_ bv0 64))))
 (= src.value ?x152))))
(assert
 (= src.invalid (or (= src.class (_ bv3 2)))))
(assert
 (let ((?x490 (ite true (_ bv0 2) (_ bv3 2))))
 (= dst.class ?x490)))
(assert
 (let ((?x1046 (bvadd (bvmul arg0 (_ bv3 64)) arg1)))
 (let ((?x560 (ite true ?x1046 (_ bv0 64))))
 (= dst.value ?x560))))
(assert
 (let (($x365 (and true false)))
 (let (($x1083 (= dst.class (_ bv3 2))))
 (= dst.invalid (or $x1083 $x365 $x365 $x365 $x365)))))
(assert
 (let (($x1655 (= dst.class (_ bv0 2))))
 (let (($x300 (= src.class (_ bv0 2))))
 (or src.invalid dst.invalid (and (distinct src.class dst.class) true) (and $x300 $x1655 (and (distinct src.value dst.value) true))))))
(assert
 (not src.invalid))
(assert
 (and (distinct dst.class (_ bv3 2)) true))
(check-sat)
(get-model)
