; Wasm translation wasm32-js llvm @_CN6corpus9upperHalfHm upperHalf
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
 (let (($x649 (and true (not (bvuge (_ bv32 64) (_ bv64 64))))))
 (let ((?x732 (ite $x649 (_ bv0 2) (ite (and true (bvuge (_ bv32 64) (_ bv64 64))) (_ bv1 2) (_ bv3 2)))))
 (= src.class ?x732))))
(assert
 (let ((?x758 ((_ extract 31 0) (bvlshr arg0 (_ bv32 64)))))
 (let (($x649 (and true (not (bvuge (_ bv32 64) (_ bv64 64))))))
 (let ((?x720 (ite $x649 ?x758 (_ bv0 32))))
 (= src.value ?x720)))))
(assert
 (= src.invalid (or (= src.class (_ bv3 2)))))
(assert
 (let ((?x1175 (ite true (_ bv0 2) (_ bv3 2))))
 (= dst.class ?x1175)))
(assert
 (let ((?x758 ((_ extract 31 0) (bvlshr arg0 (_ bv32 64)))))
 (let ((?x1076 (ite true ?x758 (_ bv0 32))))
 (= dst.value ?x1076))))
(assert
 (let (($x535 (and true false)))
 (let (($x415 (bvuge (_ bv32 64) (_ bv64 64))))
 (let (($x139 (and true $x415)))
 (let (($x1037 (= dst.class (_ bv3 2))))
 (= dst.invalid (or $x1037 $x139 $x535 $x535 $x535 $x535)))))))
(assert
 (let (($x459 (= dst.class (_ bv0 2))))
(let (($x1584 (= src.class (_ bv0 2))))
(or src.invalid dst.invalid (and (distinct src.class dst.class) true) (and $x1584 $x459 (and (distinct src.value dst.value) true))))))
(check-sat)
