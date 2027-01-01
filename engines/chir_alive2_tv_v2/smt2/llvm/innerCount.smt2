; CHIR translation llvm @_CN6corpus10innerCountHl innerCount
; class 0 return, 1 arithmetic, 2 overflow, 3 incomplete
(set-logic QF_BV)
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
 (let ((?x489 (ite true (_ bv0 2) (_ bv3 2))))
 (= src.class ?x489)))
(assert
 (let ((?x656 (bvadd (_ bv0 64) (_ bv1 64))))
 (let ((?x726 (bvadd ?x656 (_ bv1 64))))
 (let ((?x294 (bvxor (bvadd (bvxor (bvadd (bvxor arg0 (_ bv0 64)) (_ bv0 64)) ?x656) (_ bv0 64)) ?x656)))
 (let ((?x762 (bvxor (bvadd (bvxor (bvadd (bvxor (bvadd ?x294 ?x656) ?x726) (_ bv0 64)) ?x726) ?x656) ?x726)))
 (let ((?x451 (bvadd ?x762 ?x726)))
 (let ((?x685 (ite true ?x451 (_ bv0 64))))
 (= src.value ?x685))))))))
(assert
 (= src.invalid (or (= src.class (_ bv3 2)))))
(assert
 (let ((?x489 (ite true (_ bv0 2) (_ bv3 2))))
 (= dst.class ?x489)))
(assert
 (let ((?x656 (bvadd (_ bv0 64) (_ bv1 64))))
 (let ((?x726 (bvadd ?x656 (_ bv1 64))))
 (let ((?x294 (bvxor (bvadd (bvxor (bvadd (bvxor arg0 (_ bv0 64)) (_ bv0 64)) ?x656) (_ bv0 64)) ?x656)))
 (let ((?x762 (bvxor (bvadd (bvxor (bvadd (bvxor (bvadd ?x294 ?x656) ?x726) (_ bv0 64)) ?x726) ?x656) ?x726)))
 (let ((?x451 (bvadd ?x762 ?x726)))
 (let ((?x685 (ite true ?x451 (_ bv0 64))))
 (= dst.value ?x685))))))))
(assert
 (let (($x637 (and true false)))
 (let (($x417 (= dst.class (_ bv3 2))))
 (let (($x475 (or $x417 $x637 $x637 $x637 $x637 $x637 $x637 $x637 $x637 $x637 $x637 $x637 $x637 $x637 $x637 $x637 $x637 $x637 $x637 $x637 $x637 $x637 $x637 $x637 $x637 $x637 $x637 $x637 $x637 $x637 $x637 $x637 $x637 $x637 $x637 $x637 $x637 $x637 $x637 $x637 $x637 $x637 $x637)))
 (= dst.invalid $x475)))))
(assert
 (let (($x394 (= dst.class (_ bv0 2))))
(let (($x346 (= src.class (_ bv0 2))))
(or src.invalid dst.invalid (and (distinct src.class dst.class) true) (and $x346 $x394 (and (distinct src.value dst.value) true))))))
(check-sat)
