; Wave 31 llvm @_CN4wave9duoNarrowHRNY_3DuoIlE duoNarrow
; class 0 return, 1 arithmetic, 2 overflow, 3 incomplete
(set-logic QF_BV)
; benchmark generated from python API
(set-info :status unknown)
(declare-fun arg0.base () (_ BitVec 64))
(declare-fun src.class () (_ BitVec 2))
(declare-fun arg0.image () (_ BitVec 128))
(declare-fun src.value () (_ BitVec 16))
(declare-fun src.invalid () Bool)
(declare-fun dst.class () (_ BitVec 2))
(declare-fun dst.value () (_ BitVec 16))
(declare-fun dst.invalid () Bool)
(assert
 (and (distinct arg0.base (_ bv0 64)) true))
(assert
 (= (bvand arg0.base (_ bv7 64)) (_ bv0 64)))
(assert
 (bvule arg0.base (_ bv18446744073709551599 64)))
(assert
 (let (($x275 (and true (not (bvuge (_ bv8 64) (_ bv64 64))))))
 (let ((?x637 (ite $x275 (_ bv0 2) (ite (and true (bvuge (_ bv8 64) (_ bv64 64))) (_ bv1 2) (_ bv3 2)))))
 (= src.class ?x637))))
(assert
 (let ((?x588 ((_ extract 15 0) (bvashr ((_ extract 63 0) arg0.image) (_ bv8 64)))))
 (let (($x275 (and true (not (bvuge (_ bv8 64) (_ bv64 64))))))
 (let ((?x7 (ite $x275 ?x588 (_ bv0 16))))
 (= src.value ?x7)))))
(assert
 (= src.invalid (or (= src.class (_ bv3 2)))))
(assert
 (let ((?x628 (ite true (_ bv0 2) (_ bv3 2))))
 (= dst.class ?x628)))
(assert
 (let ((?x588 ((_ extract 15 0) (bvashr ((_ extract 63 0) arg0.image) (_ bv8 64)))))
 (let ((?x653 (ite true ?x588 (_ bv0 16))))
 (= dst.value ?x653))))
(assert
 (let (($x553 (and true false)))
 (let (($x526 (bvuge (_ bv8 64) (_ bv64 64))))
 (let (($x376 (and true $x526)))
 (let (($x680 (and (distinct (bvand (bvadd arg0.base (_ bv0 64)) (_ bv0 64)) (_ bv0 64)) true)))
 (let (($x517 (and true $x680)))
 (let (($x475 (= dst.class (_ bv3 2))))
 (= dst.invalid (or $x475 $x553 $x517 $x376 $x553 $x553)))))))))
(assert
 (let (($x71 (= dst.class (_ bv0 2))))
(let (($x407 (= src.class (_ bv0 2))))
(or src.invalid dst.invalid (and (distinct src.class dst.class) true) (and $x407 $x71 (and (distinct src.value dst.value) true))))))
(check-sat)
