; CHIR translation llvm @_CN6corpus11tryUnsignedHjj tryUnsigned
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
 (let ((?x113 (ite $x394 (_ bv0 2) (ite (not $x394) (_ bv0 2) (_ bv3 2)))))
 (= src.class ?x113))))
(assert
 (let ((?x166 (bvadd (_ bv0 32) arg0)))
 (let (($x394 (= arg1 (_ bv0 32))))
 (let ((?x484 (ite $x394 ?x166 (ite (not $x394) (bvadd (bvudiv arg0 arg1) arg0) (_ bv0 32)))))
 (= src.value ?x484)))))
(assert
 (= src.invalid (or (= src.class (_ bv3 2)))))
(assert
 (let (($x394 (= arg1 (_ bv0 32))))
 (let ((?x113 (ite $x394 (_ bv0 2) (ite (not $x394) (_ bv0 2) (_ bv3 2)))))
 (= dst.class ?x113))))
(assert
 (let ((?x166 (bvadd (_ bv0 32) arg0)))
 (let (($x394 (= arg1 (_ bv0 32))))
 (let ((?x484 (ite $x394 ?x166 (ite (not $x394) (bvadd (bvudiv arg0 arg1) arg0) (_ bv0 32)))))
 (= dst.value ?x484)))))
(assert
 (let (($x394 (= arg1 (_ bv0 32))))
 (let (($x653 (and $x394 false)))
 (let (($x37 (not $x394)))
 (let (($x679 (and $x37 false)))
 (let (($x466 (and $x37 $x394)))
 (let (($x494 (and true false)))
 (let (($x444 (= dst.class (_ bv3 2))))
 (let (($x731 (or $x444 $x494 $x466 $x679 $x679 $x679 $x679 $x679 $x653 $x653 $x653 $x653 $x653)))
 (= dst.invalid $x731))))))))))
(assert
 (let (($x397 (= dst.class (_ bv0 2))))
(let (($x661 (= src.class (_ bv0 2))))
(or src.invalid dst.invalid (and (distinct src.class dst.class) true) (and $x661 $x397 (and (distinct src.value dst.value) true))))))
(check-sat)
