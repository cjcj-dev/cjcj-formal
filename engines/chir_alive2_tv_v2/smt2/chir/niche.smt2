; CHIR translation chir @_CN6corpus5nicheHNNat6OptionICNat6ObjectEEi niche
; class 0 return, 1 arithmetic, 2 overflow, 3 incomplete
(set-logic QF_BV)
; benchmark generated from python API
(set-info :status unknown)
(declare-fun arg0.ref () (_ BitVec 64))
(declare-fun arg0.none () (_ BitVec 1))
(declare-fun src.class () (_ BitVec 2))
(declare-fun arg1 () (_ BitVec 32))
(declare-fun src.value () (_ BitVec 32))
(declare-fun src.invalid () Bool)
(declare-fun dst.class () (_ BitVec 2))
(declare-fun dst.value () (_ BitVec 32))
(declare-fun dst.invalid () Bool)
(assert
 (and (distinct arg0.ref (_ bv0 64)) true))
(assert
 (let (($x155 (= arg0.none (_ bv0 1))))
 (let ((?x528 (ite $x155 (_ bv0 2) (ite (and (not $x155) (= arg0.none (_ bv1 1))) (_ bv0 2) (_ bv3 2)))))
 (= src.class ?x528))))
(assert
 (let (($x155 (= arg0.none (_ bv0 1))))
 (let ((?x764 (ite $x155 arg1 (ite (and (not $x155) (= arg0.none (_ bv1 1))) (_ bv4294967295 32) (_ bv0 32)))))
 (= src.value ?x764))))
(assert
 (let (($x155 (= arg0.none (_ bv0 1))))
 (let (($x157 (not $x155)))
 (let (($x164 (and $x157 (not (= arg0.none (_ bv1 1))))))
 (let (($x165 (and $x164 true)))
 (let (($x637 (= src.class (_ bv3 2))))
 (= src.invalid (or $x637 $x165))))))))
(assert
 (let (($x155 (= arg0.none (_ bv0 1))))
 (let ((?x528 (ite $x155 (_ bv0 2) (ite (and (not $x155) (= arg0.none (_ bv1 1))) (_ bv0 2) (_ bv3 2)))))
 (= dst.class ?x528))))
(assert
 (let (($x155 (= arg0.none (_ bv0 1))))
 (let ((?x764 (ite $x155 arg1 (ite (and (not $x155) (= arg0.none (_ bv1 1))) (_ bv4294967295 32) (_ bv0 32)))))
 (= dst.value ?x764))))
(assert
 (let (($x155 (= arg0.none (_ bv0 1))))
 (let (($x157 (not $x155)))
 (let (($x164 (and $x157 (not (= arg0.none (_ bv1 1))))))
 (let (($x165 (and $x164 true)))
 (let (($x646 (= dst.class (_ bv3 2))))
 (= dst.invalid (or $x646 $x165))))))))
(assert
 (let (($x456 (= dst.class (_ bv0 2))))
(let (($x555 (= src.class (_ bv0 2))))
(or src.invalid dst.invalid (and (distinct src.class dst.class) true) (and $x555 $x456 (and (distinct src.value dst.value) true))))))
(check-sat)
