; Wave 32 wasm32-js llvm @_CN4wave9upperHalfHm high_half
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
 (let (($x452 (and true (not (bvuge (_ bv32 64) (_ bv64 64))))))
 (let ((?x797 (ite $x452 (_ bv0 2) (ite (and true (bvuge (_ bv32 64) (_ bv64 64))) (_ bv1 2) (_ bv3 2)))))
 (= src.class ?x797))))
(assert
 (let ((?x453 ((_ extract 31 0) (bvlshr arg0 (_ bv32 64)))))
 (let (($x452 (and true (not (bvuge (_ bv32 64) (_ bv64 64))))))
 (let ((?x385 (ite $x452 ?x453 (_ bv0 32))))
 (= src.value ?x385)))))
(assert
 (= src.invalid (or (= src.class (_ bv3 2)))))
(assert
 (let ((?x764 (ite true (_ bv0 2) (_ bv3 2))))
 (= dst.class ?x764)))
(assert
 (let ((?x1161 ((_ extract 31 0) (bvlshr arg0 (_ bv16 64)))))
 (let ((?x425 (ite true ?x1161 (_ bv0 32))))
 (= dst.value ?x425))))
(assert
 (let (($x771 (and true false)))
 (let (($x255 (and true (bvuge (_ bv16 64) (_ bv64 64)))))
 (let (($x1037 (= dst.class (_ bv3 2))))
 (= dst.invalid (or $x1037 $x255 $x771 $x771 $x771 $x771))))))
(assert
 (let (($x617 (= dst.class (_ bv0 2))))
 (let (($x92 (= src.class (_ bv0 2))))
 (or src.invalid dst.invalid (and (distinct src.class dst.class) true) (and $x92 $x617 (and (distinct src.value dst.value) true))))))
(assert
 (not src.invalid))
(assert
 (and (distinct dst.class (_ bv3 2)) true))
(check-sat)
(get-model)
