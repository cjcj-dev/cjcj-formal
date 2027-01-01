; CHIR translation chir @_CN6corpus9nicheFlipHNNat6OptionICNat6ObjectEEb nicheFlip
; class 0 return, 1 arithmetic, 2 overflow, 3 incomplete
(set-logic QF_BV)
; benchmark generated from python API
(set-info :status unknown)
(declare-fun arg0.ref () (_ BitVec 64))
(declare-fun arg0.none () (_ BitVec 1))
(declare-fun src.class () (_ BitVec 2))
(declare-fun arg1 () (_ BitVec 1))
(declare-fun src.value () (_ BitVec 1))
(declare-fun src.invalid () Bool)
(declare-fun dst.class () (_ BitVec 2))
(declare-fun dst.value () (_ BitVec 1))
(declare-fun dst.invalid () Bool)
(assert
 (and (distinct arg0.ref (_ bv0 64)) true))
(assert
 (let (($x664 (= arg0.none (_ bv1 1))))
 (let ((?x190 (ite $x664 (_ bv0 2) (ite (and (not $x664) (= arg0.none (_ bv0 1))) (_ bv0 2) (_ bv3 2)))))
 (= src.class ?x190))))
(assert
 (let ((?x281 (bvnot arg1)))
 (let (($x155 (= arg0.none (_ bv0 1))))
 (let (($x664 (= arg0.none (_ bv1 1))))
 (let (($x163 (not $x664)))
 (let (($x197 (and $x163 $x155)))
 (let ((?x316 (ite $x664 arg1 (ite $x197 ?x281 (_ bv0 1)))))
 (= src.value ?x316))))))))
(assert
 (let (($x664 (= arg0.none (_ bv1 1))))
 (let (($x163 (not $x664)))
 (let (($x492 (and $x163 (not (= arg0.none (_ bv0 1))))))
 (let (($x189 (and $x492 true)))
 (let (($x192 (= src.class (_ bv3 2))))
 (= src.invalid (or $x192 $x189))))))))
(assert
 (let (($x664 (= arg0.none (_ bv1 1))))
 (let ((?x190 (ite $x664 (_ bv0 2) (ite (and (not $x664) (= arg0.none (_ bv0 1))) (_ bv0 2) (_ bv3 2)))))
 (= dst.class ?x190))))
(assert
 (let ((?x281 (bvnot arg1)))
 (let (($x155 (= arg0.none (_ bv0 1))))
 (let (($x664 (= arg0.none (_ bv1 1))))
 (let (($x163 (not $x664)))
 (let (($x197 (and $x163 $x155)))
 (let ((?x316 (ite $x664 arg1 (ite $x197 ?x281 (_ bv0 1)))))
 (= dst.value ?x316))))))))
(assert
 (let (($x664 (= arg0.none (_ bv1 1))))
 (let (($x163 (not $x664)))
 (let (($x492 (and $x163 (not (= arg0.none (_ bv0 1))))))
 (let (($x189 (and $x492 true)))
 (let (($x371 (= dst.class (_ bv3 2))))
 (= dst.invalid (or $x371 $x189))))))))
(assert
 (let (($x626 (= dst.class (_ bv0 2))))
(let (($x456 (= src.class (_ bv0 2))))
(or src.invalid dst.invalid (and (distinct src.class dst.class) true) (and $x456 $x626 (and (distinct src.value dst.value) true))))))
(check-sat)
