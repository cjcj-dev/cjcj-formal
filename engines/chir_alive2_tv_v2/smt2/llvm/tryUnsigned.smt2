; Wave 31 llvm @_CN4wave11tryUnsignedHjj tryUnsigned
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
 (let (($x713 (= arg1 (_ bv0 32))))
 (let ((?x113 (ite $x713 (_ bv0 2) (ite (not $x713) (_ bv0 2) (_ bv3 2)))))
 (= src.class ?x113))))
(assert
 (let ((?x600 (bvadd (_ bv0 32) arg0)))
 (let (($x713 (= arg1 (_ bv0 32))))
 (let ((?x66 (ite $x713 ?x600 (ite (not $x713) (bvadd (bvudiv arg0 arg1) arg0) (_ bv0 32)))))
 (= src.value ?x66)))))
(assert
 (= src.invalid (or (= src.class (_ bv3 2)))))
(assert
 (let (($x713 (= arg1 (_ bv0 32))))
 (let ((?x113 (ite $x713 (_ bv0 2) (ite (not $x713) (_ bv0 2) (_ bv3 2)))))
 (= dst.class ?x113))))
(assert
 (let ((?x600 (bvadd (_ bv0 32) arg0)))
 (let (($x713 (= arg1 (_ bv0 32))))
 (let ((?x66 (ite $x713 ?x600 (ite (not $x713) (bvadd (bvudiv arg0 arg1) arg0) (_ bv0 32)))))
 (= dst.value ?x66)))))
(assert
 (let (($x713 (= arg1 (_ bv0 32))))
 (let (($x460 (and $x713 false)))
 (let (($x857 (not $x713)))
 (let (($x579 (and $x857 false)))
 (let (($x466 (and $x857 $x713)))
 (let (($x494 (and true false)))
 (let (($x444 (= dst.class (_ bv3 2))))
 (let (($x277 (or $x444 $x494 $x466 $x579 $x579 $x579 $x579 $x579 $x460 $x460 $x460 $x460 $x460)))
 (= dst.invalid $x277))))))))))
(assert
 (let (($x397 (= dst.class (_ bv0 2))))
(let (($x661 (= src.class (_ bv0 2))))
(or src.invalid dst.invalid (and (distinct src.class dst.class) true) (and $x661 $x397 (and (distinct src.value dst.value) true))))))
(check-sat)
