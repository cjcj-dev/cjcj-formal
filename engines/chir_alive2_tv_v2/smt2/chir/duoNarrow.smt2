; CHIR translation chir @_CN6corpus9duoNarrowHRNY_3DuoIlE duoNarrow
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
 (let ((?x345 (ite $x275 (_ bv0 2) (ite (and true (bvuge (_ bv8 64) (_ bv64 64))) (_ bv1 2) (_ bv3 2)))))
 (= src.class ?x345))))
(assert
 (let ((?x588 ((_ extract 15 0) (bvashr ((_ extract 63 0) arg0.image) (_ bv8 64)))))
 (let (($x275 (and true (not (bvuge (_ bv8 64) (_ bv64 64))))))
 (let ((?x589 (ite $x275 ?x588 (_ bv0 16))))
 (= src.value ?x589)))))
(assert
 (= src.invalid (or (= src.class (_ bv3 2)))))
(assert
 (let (($x275 (and true (not (bvuge (_ bv8 64) (_ bv64 64))))))
 (let ((?x345 (ite $x275 (_ bv0 2) (ite (and true (bvuge (_ bv8 64) (_ bv64 64))) (_ bv1 2) (_ bv3 2)))))
 (= dst.class ?x345))))
(assert
 (let ((?x588 ((_ extract 15 0) (bvashr ((_ extract 63 0) arg0.image) (_ bv8 64)))))
 (let (($x275 (and true (not (bvuge (_ bv8 64) (_ bv64 64))))))
 (let ((?x589 (ite $x275 ?x588 (_ bv0 16))))
 (= dst.value ?x589)))))
(assert
 (= dst.invalid (or (= dst.class (_ bv3 2)))))
(assert
 (let (($x513 (= dst.class (_ bv0 2))))
(let (($x388 (= src.class (_ bv0 2))))
(or src.invalid dst.invalid (and (distinct src.class dst.class) true) (and $x388 $x513 (and (distinct src.value dst.value) true))))))
(check-sat)
