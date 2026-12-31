; Wave 32 wasm32-js llvm @_CN4wave11tryUnsignedHjj tryUnsigned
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
 (let (($x1088 (= arg1 (_ bv0 32))))
 (let ((?x129 (ite $x1088 (_ bv0 2) (ite (not $x1088) (_ bv0 2) (_ bv3 2)))))
 (= src.class ?x129))))
(assert
 (let ((?x707 (bvadd (_ bv0 32) arg0)))
 (let (($x1088 (= arg1 (_ bv0 32))))
 (let ((?x719 (ite $x1088 ?x707 (ite (not $x1088) (bvadd (bvudiv arg0 arg1) arg0) (_ bv0 32)))))
 (= src.value ?x719)))))
(assert
 (= src.invalid (or (= src.class (_ bv3 2)))))
(assert
 (let (($x1088 (= arg1 (_ bv0 32))))
 (let ((?x129 (ite $x1088 (_ bv0 2) (ite (not $x1088) (_ bv0 2) (_ bv3 2)))))
 (= dst.class ?x129))))
(assert
 (let ((?x707 (bvadd (_ bv0 32) arg0)))
 (let (($x1088 (= arg1 (_ bv0 32))))
 (let ((?x719 (ite $x1088 ?x707 (ite (not $x1088) (bvadd (bvudiv arg0 arg1) arg0) (_ bv0 32)))))
 (= dst.value ?x719)))))
(assert
 (let (($x1088 (= arg1 (_ bv0 32))))
 (let (($x1085 (and $x1088 false)))
 (let (($x250 (not $x1088)))
 (let (($x453 (and $x250 false)))
 (let (($x660 (and $x250 $x1088)))
 (let (($x365 (and true false)))
 (let (($x624 (= dst.class (_ bv3 2))))
 (let (($x113 (or $x624 $x365 $x365 $x660 $x453 $x453 $x453 $x453 $x453 $x453 $x453 $x453 $x453 $x453 $x1085 $x1085 $x1085 $x1085 $x1085 $x1085 $x1085 $x1085 $x1085 $x1085)))
 (= dst.invalid $x113))))))))))
(assert
 (let (($x1142 (= dst.class (_ bv0 2))))
(let (($x579 (= src.class (_ bv0 2))))
(or src.invalid dst.invalid (and (distinct src.class dst.class) true) (and $x579 $x1142 (and (distinct src.value dst.value) true))))))
(check-sat)
