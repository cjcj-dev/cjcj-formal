; Wasm translation wasm32-js llvm @_CN6corpus7coupledHll coupled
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
 (let ((?x105 (ite true (_ bv0 2) (_ bv3 2))))
 (= src.class ?x105)))
(assert
 (let ((?x303 (bvadd arg0 arg1)))
 (let ((?x294 (bvadd arg1 ?x303)))
 (let ((?x228 (bvadd ?x303 ?x294)))
 (let ((?x363 (bvadd ?x294 ?x228)))
 (let ((?x297 (bvxor ?x363 (bvadd ?x228 ?x363))))
 (let ((?x362 (ite true ?x297 (_ bv0 64))))
 (= src.value ?x362))))))))
(assert
 (= src.invalid (or (= src.class (_ bv3 2)))))
(assert
 (let ((?x105 (ite true (_ bv0 2) (_ bv3 2))))
 (= dst.class ?x105)))
(assert
 (let ((?x303 (bvadd arg0 arg1)))
 (let ((?x294 (bvadd arg1 ?x303)))
 (let ((?x228 (bvadd ?x303 ?x294)))
 (let ((?x363 (bvadd ?x294 ?x228)))
 (let ((?x297 (bvxor ?x363 (bvadd ?x228 ?x363))))
 (let ((?x362 (ite true ?x297 (_ bv0 64))))
 (= dst.value ?x362))))))))
(assert
 (let (($x17 (and true false)))
 (let (($x279 (= dst.class (_ bv3 2))))
 (let (($x213 (or $x279 $x17 $x17 $x17 $x17 $x17 $x17 $x17 $x17 $x17 $x17 $x17 $x17 $x17 $x17 $x17 $x17 $x17 $x17 $x17 $x17 $x17 $x17 $x17 $x17 $x17 $x17 $x17 $x17 $x17 $x17 $x17 $x17 $x17 $x17 $x17 $x17 $x17 $x17 $x17 $x17 $x17 $x17 $x17 $x17 $x17 $x17 $x17 $x17 $x17 $x17 $x17 $x17 $x17 $x17 $x17 $x17 $x17 $x17 $x17 $x17 $x17 $x17 $x17 $x17 $x17 $x17 $x17 $x17 $x17 $x17 $x17 $x17 $x17 $x17 $x17 $x17)))
 (= dst.invalid $x213)))))
(assert
 (let (($x165 (= dst.class (_ bv0 2))))
(let (($x332 (= src.class (_ bv0 2))))
(or src.invalid dst.invalid (and (distinct src.class dst.class) true) (and $x332 $x165 (and (distinct src.value dst.value) true))))))
(check-sat)
