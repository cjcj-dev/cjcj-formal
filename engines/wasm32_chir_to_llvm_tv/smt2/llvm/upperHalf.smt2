; Wave 32 wasm32-js llvm @_CN4wave9upperHalfHm upperHalf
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
 (let ((?x1038 (ite $x452 (_ bv0 2) (ite (and true (bvuge (_ bv32 64) (_ bv64 64))) (_ bv1 2) (_ bv3 2)))))
 (= src.class ?x1038))))
(assert
 (let ((?x453 ((_ extract 31 0) (bvlshr arg0 (_ bv32 64)))))
 (let (($x452 (and true (not (bvuge (_ bv32 64) (_ bv64 64))))))
 (let ((?x62 (ite $x452 ?x453 (_ bv0 32))))
 (= src.value ?x62)))))
(assert
 (= src.invalid (or (= src.class (_ bv3 2)))))
(assert
 (let ((?x753 (ite true (_ bv0 2) (_ bv3 2))))
 (= dst.class ?x753)))
(assert
 (let ((?x453 ((_ extract 31 0) (bvlshr arg0 (_ bv32 64)))))
 (let ((?x1927 (ite true ?x453 (_ bv0 32))))
 (= dst.value ?x1927))))
(assert
 (let (($x771 (and true false)))
 (let (($x623 (bvuge (_ bv32 64) (_ bv64 64))))
 (let (($x786 (and true $x623)))
 (let (($x701 (= dst.class (_ bv3 2))))
 (= dst.invalid (or $x701 $x786 $x771 $x771 $x771 $x771)))))))
(assert
 (let (($x385 (= dst.class (_ bv0 2))))
(let (($x797 (= src.class (_ bv0 2))))
(or src.invalid dst.invalid (and (distinct src.class dst.class) true) (and $x797 $x385 (and (distinct src.value dst.value) true))))))
(check-sat)
