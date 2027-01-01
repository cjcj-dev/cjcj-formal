; CHIR translation chir @_CN6corpus7remBiasHii remBias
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
 (let (($x266 (= arg1 (_ bv0 32))))
 (let (($x18 (not $x266)))
 (let (($x392 (and true $x18)))
 (let ((?x228 (ite $x392 (_ bv0 2) (ite (and true $x266) (_ bv1 2) (_ bv3 2)))))
 (= src.class ?x228))))))
(assert
 (let ((?x825 (bvadd arg0 (_ bv3 32))))
 (let ((?x186 (bvsrem ?x825 arg1)))
 (let (($x266 (= arg1 (_ bv0 32))))
 (let (($x18 (not $x266)))
 (let (($x392 (and true $x18)))
 (let ((?x89 (ite $x392 ?x186 (_ bv0 32))))
 (= src.value ?x89))))))))
(assert
 (= src.invalid (or (= src.class (_ bv3 2)))))
(assert
 (let (($x266 (= arg1 (_ bv0 32))))
 (let (($x18 (not $x266)))
 (let (($x392 (and true $x18)))
 (let ((?x228 (ite $x392 (_ bv0 2) (ite (and true $x266) (_ bv1 2) (_ bv3 2)))))
 (= dst.class ?x228))))))
(assert
 (let ((?x825 (bvadd arg0 (_ bv3 32))))
 (let ((?x186 (bvsrem ?x825 arg1)))
 (let (($x266 (= arg1 (_ bv0 32))))
 (let (($x18 (not $x266)))
 (let (($x392 (and true $x18)))
 (let ((?x89 (ite $x392 ?x186 (_ bv0 32))))
 (= dst.value ?x89))))))))
(assert
 (= dst.invalid (or (= dst.class (_ bv3 2)))))
(assert
 (let (($x136 (= dst.class (_ bv0 2))))
(let (($x547 (= src.class (_ bv0 2))))
(or src.invalid dst.invalid (and (distinct src.class dst.class) true) (and $x547 $x136 (and (distinct src.value dst.value) true))))))
(check-sat)
