; CHIR translation chir @_CN6corpus7divBiasHss divBias
; class 0 return, 1 arithmetic, 2 overflow, 3 incomplete
(set-logic QF_BV)
; benchmark generated from python API
(set-info :status unknown)
(declare-fun arg1 () (_ BitVec 16))
(declare-fun src.class () (_ BitVec 2))
(declare-fun arg0 () (_ BitVec 16))
(declare-fun src.value () (_ BitVec 16))
(declare-fun src.invalid () Bool)
(declare-fun dst.class () (_ BitVec 2))
(declare-fun dst.value () (_ BitVec 16))
(declare-fun dst.invalid () Bool)
(assert
 (let (($x326 (= arg1 (_ bv0 16))))
 (let (($x381 (not $x326)))
 (let (($x334 (and true $x381)))
 (let ((?x638 (ite $x334 (_ bv0 2) (ite (and true $x326) (_ bv1 2) (_ bv3 2)))))
 (= src.class ?x638))))))
(assert
 (let ((?x631 (bvsub arg0 (_ bv1 16))))
 (let ((?x329 (bvsdiv ?x631 arg1)))
 (let (($x326 (= arg1 (_ bv0 16))))
 (let (($x381 (not $x326)))
 (let (($x334 (and true $x381)))
 (let ((?x377 (ite $x334 ?x329 (_ bv0 16))))
 (= src.value ?x377))))))))
(assert
 (= src.invalid (or (= src.class (_ bv3 2)))))
(assert
 (let (($x326 (= arg1 (_ bv0 16))))
 (let (($x381 (not $x326)))
 (let (($x334 (and true $x381)))
 (let ((?x638 (ite $x334 (_ bv0 2) (ite (and true $x326) (_ bv1 2) (_ bv3 2)))))
 (= dst.class ?x638))))))
(assert
 (let ((?x631 (bvsub arg0 (_ bv1 16))))
 (let ((?x329 (bvsdiv ?x631 arg1)))
 (let (($x326 (= arg1 (_ bv0 16))))
 (let (($x381 (not $x326)))
 (let (($x334 (and true $x381)))
 (let ((?x377 (ite $x334 ?x329 (_ bv0 16))))
 (= dst.value ?x377))))))))
(assert
 (= dst.invalid (or (= dst.class (_ bv3 2)))))
(assert
 (let (($x502 (= dst.class (_ bv0 2))))
(let (($x513 (= src.class (_ bv0 2))))
(or src.invalid dst.invalid (and (distinct src.class dst.class) true) (and $x513 $x502 (and (distinct src.value dst.value) true))))))
(check-sat)
