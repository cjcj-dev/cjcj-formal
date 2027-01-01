; CHIR translation chir @_CN6corpus10innerCountHl innerCount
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
 (let ((?x338 (ite true (_ bv0 2) (_ bv3 2))))
 (= src.class ?x338)))
(assert
 (let ((?x656 (bvadd (_ bv0 64) (_ bv1 64))))
 (let ((?x726 (bvadd ?x656 (_ bv1 64))))
 (let ((?x294 (bvxor (bvadd (bvxor (bvadd (bvxor arg0 (_ bv0 64)) (_ bv0 64)) ?x656) (_ bv0 64)) ?x656)))
 (let ((?x762 (bvxor (bvadd (bvxor (bvadd (bvxor (bvadd ?x294 ?x656) ?x726) (_ bv0 64)) ?x726) ?x656) ?x726)))
 (let ((?x451 (bvadd ?x762 ?x726)))
 (let ((?x275 (ite true ?x451 (_ bv0 64))))
 (= src.value ?x275))))))))
(assert
 (= src.invalid (or (= src.class (_ bv3 2)))))
(assert
 (let ((?x338 (ite true (_ bv0 2) (_ bv3 2))))
 (= dst.class ?x338)))
(assert
 (let ((?x656 (bvadd (_ bv0 64) (_ bv1 64))))
 (let ((?x726 (bvadd ?x656 (_ bv1 64))))
 (let ((?x294 (bvxor (bvadd (bvxor (bvadd (bvxor arg0 (_ bv0 64)) (_ bv0 64)) ?x656) (_ bv0 64)) ?x656)))
 (let ((?x762 (bvxor (bvadd (bvxor (bvadd (bvxor (bvadd ?x294 ?x656) ?x726) (_ bv0 64)) ?x726) ?x656) ?x726)))
 (let ((?x451 (bvadd ?x762 ?x726)))
 (let ((?x275 (ite true ?x451 (_ bv0 64))))
 (= dst.value ?x275))))))))
(assert
 (= dst.invalid (or (= dst.class (_ bv3 2)))))
(assert
 (let (($x371 (= dst.class (_ bv0 2))))
(let (($x685 (= src.class (_ bv0 2))))
(or src.invalid dst.invalid (and (distinct src.class dst.class) true) (and $x685 $x371 (and (distinct src.value dst.value) true))))))
(check-sat)
