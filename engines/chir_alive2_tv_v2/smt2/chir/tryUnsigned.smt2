; CHIR translation chir @_CN6corpus11tryUnsignedHjj tryUnsigned
; class 0 return, 1 arithmetic, 2 overflow, 3 incomplete
(set-logic QF_BV)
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
 (let (($x394 (= arg1 (_ bv0 32))))
 (let ((?x275 (ite $x394 (_ bv0 2) (ite (not $x394) (_ bv0 2) (_ bv3 2)))))
 (= src.class ?x275))))
(assert
 (let ((?x166 (bvadd (_ bv0 32) arg0)))
 (let (($x394 (= arg1 (_ bv0 32))))
 (let ((?x502 (ite $x394 ?x166 (ite (not $x394) (bvadd (bvudiv arg0 arg1) arg0) (_ bv0 32)))))
 (= src.value ?x502)))))
(assert
 (= src.invalid (or (= src.class (_ bv3 2)))))
(assert
 (let (($x394 (= arg1 (_ bv0 32))))
 (let ((?x275 (ite $x394 (_ bv0 2) (ite (not $x394) (_ bv0 2) (_ bv3 2)))))
 (= dst.class ?x275))))
(assert
 (let ((?x166 (bvadd (_ bv0 32) arg0)))
 (let (($x394 (= arg1 (_ bv0 32))))
 (let ((?x502 (ite $x394 ?x166 (ite (not $x394) (bvadd (bvudiv arg0 arg1) arg0) (_ bv0 32)))))
 (= dst.value ?x502)))))
(assert
 (= dst.invalid (or (= dst.class (_ bv3 2)))))
(assert
 (let (($x484 (= dst.class (_ bv0 2))))
(let (($x113 (= src.class (_ bv0 2))))
(or src.invalid dst.invalid (and (distinct src.class dst.class) true) (and $x113 $x484 (and (distinct src.value dst.value) true))))))
(check-sat)
