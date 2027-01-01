; Wasm translation wasm32-js llvm @_CN6corpus11tryUnsignedHjj tryUnsigned
; class 0 return, 1 arithmetic, 2 overflow, 3 incomplete
(set-logic QF_UFBV)
; benchmark generated from python API
(set-info :status unknown)
(declare-fun arg1 () (_ BitVec 32))
(declare-fun src.class () (_ BitVec 2))
(declare-fun arg0 () (_ BitVec 32))
(declare-fun src.value () (_ BitVec 32))
(declare-fun src.invalid () Bool)
(declare-fun dst.class () (_ BitVec 2))
(declare-fun dst.value () (_ BitVec 32))
(declare-fun dst.invalid () Bool)
(assert
 (let (($x1084 (= arg1 (_ bv0 32))))
 (let ((?x660 (ite $x1084 (_ bv0 2) (ite (not $x1084) (_ bv0 2) (_ bv3 2)))))
 (= src.class ?x660))))
(assert
 (let ((?x550 (bvadd (_ bv0 32) arg0)))
 (let (($x1084 (= arg1 (_ bv0 32))))
 (let ((?x818 (ite $x1084 ?x550 (ite (not $x1084) (bvadd (bvudiv arg0 arg1) arg0) (_ bv0 32)))))
 (= src.value ?x818)))))
(assert
 (= src.invalid (or (= src.class (_ bv3 2)))))
(assert
 (let (($x1084 (= arg1 (_ bv0 32))))
 (let ((?x660 (ite $x1084 (_ bv0 2) (ite (not $x1084) (_ bv0 2) (_ bv3 2)))))
 (= dst.class ?x660))))
(assert
 (let ((?x550 (bvadd (_ bv0 32) arg0)))
 (let (($x1084 (= arg1 (_ bv0 32))))
 (let ((?x818 (ite $x1084 ?x550 (ite (not $x1084) (bvadd (bvudiv arg0 arg1) arg0) (_ bv0 32)))))
 (= dst.value ?x818)))))
(assert
 (let (($x1084 (= arg1 (_ bv0 32))))
 (let (($x809 (and $x1084 false)))
 (let (($x42 (not $x1084)))
 (let (($x500 (and $x42 false)))
 (let (($x987 (and $x42 $x1084)))
 (let (($x365 (and true false)))
 (let (($x594 (= dst.class (_ bv3 2))))
 (let (($x403 (or $x594 $x365 $x365 $x987 $x500 $x500 $x500 $x500 $x500 $x500 $x500 $x500 $x500 $x500 $x809 $x809 $x809 $x809 $x809 $x809 $x809 $x809 $x809 $x809)))
 (= dst.invalid $x403))))))))))
(assert
 (let (($x431 (= dst.class (_ bv0 2))))
(let (($x579 (= src.class (_ bv0 2))))
(or src.invalid dst.invalid (and (distinct src.class dst.class) true) (and $x579 $x431 (and (distinct src.value dst.value) true))))))
(check-sat)
