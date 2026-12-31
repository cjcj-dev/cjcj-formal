; Wave 32 wasm32-js llvm @_CN4wave9splitSignHl splitSign
; class 0 return, 1 arithmetic, 2 overflow, 3 incomplete
(set-logic QF_UFBV)
; benchmark generated from python API
(set-info :status unknown)
(declare-fun src.class () (_ BitVec 2))
(declare-fun arg0 () (_ BitVec 64))
(declare-fun src.value () (_ BitVec 64))
(declare-fun src.invalid () Bool)
(declare-fun dst.class () (_ BitVec 2))
(declare-fun dst.value () (_ BitVec 64))
(declare-fun dst.invalid () Bool)
(assert
 (let (($x752 (and true (not (bvuge (_ bv63 64) (_ bv64 64))))))
 (let ((?x850 (ite $x752 (_ bv0 2) (ite (and true (bvuge (_ bv63 64) (_ bv64 64))) (_ bv1 2) (_ bv3 2)))))
 (= src.class ?x850))))
(assert
 (let ((?x1927 (bvxor arg0 (bvashr arg0 (_ bv63 64)))))
 (let (($x752 (and true (not (bvuge (_ bv63 64) (_ bv64 64))))))
 (let ((?x1386 (ite $x752 ?x1927 (_ bv0 64))))
 (= src.value ?x1386)))))
(assert
 (= src.invalid (or (= src.class (_ bv3 2)))))
(assert
 (let ((?x798 (ite true (_ bv0 2) (_ bv3 2))))
 (= dst.class ?x798)))
(assert
 (let ((?x1927 (bvxor arg0 (bvashr arg0 (_ bv63 64)))))
 (let ((?x1066 (ite true ?x1927 (_ bv0 64))))
 (= dst.value ?x1066))))
(assert
 (let (($x365 (and true false)))
 (let (($x361 (bvuge (_ bv63 64) (_ bv64 64))))
 (let (($x101 (and true $x361)))
 (let (($x1072 (= dst.class (_ bv3 2))))
 (= dst.invalid (or $x1072 $x101 $x365 $x365 $x365 $x365)))))))
(assert
 (let (($x892 (= dst.class (_ bv0 2))))
(let (($x599 (= src.class (_ bv0 2))))
(or src.invalid dst.invalid (and (distinct src.class dst.class) true) (and $x599 $x892 (and (distinct src.value dst.value) true))))))
(check-sat)
