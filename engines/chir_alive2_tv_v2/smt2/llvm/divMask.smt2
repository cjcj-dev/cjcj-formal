; CHIR translation llvm @_CN6corpus7divMaskHtt divMask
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
 (let (($x296 (and true (not (= (bvor arg1 (_ bv1 16)) (_ bv0 16))))))
 (let ((?x522 (ite $x296 (_ bv0 2) (ite (and true (= (bvor arg1 (_ bv1 16)) (_ bv0 16))) (_ bv1 2) (_ bv3 2)))))
 (= src.class ?x522))))
(assert
 (let ((?x446 (bvand (bvudiv arg0 (bvor arg1 (_ bv1 16))) (_ bv63 16))))
 (let (($x296 (and true (not (= (bvor arg1 (_ bv1 16)) (_ bv0 16))))))
 (let ((?x482 (ite $x296 ?x446 (_ bv0 16))))
 (= src.value ?x482)))))
(assert
 (= src.invalid (or (= src.class (_ bv3 2)))))
(assert
 (let ((?x629 (ite true (_ bv0 2) (_ bv3 2))))
 (= dst.class ?x629)))
(assert
 (let ((?x446 (bvand (bvudiv arg0 (bvor arg1 (_ bv1 16))) (_ bv63 16))))
 (let ((?x666 (ite true ?x446 (_ bv0 16))))
 (= dst.value ?x666))))
(assert
 (let (($x70 (and true false)))
 (let ((?x507 (bvor arg1 (_ bv1 16))))
 (let (($x54 (= ?x507 (_ bv0 16))))
 (let (($x12 (and true $x54)))
 (let (($x465 (= dst.class (_ bv3 2))))
 (= dst.invalid (or $x465 $x12 $x70 $x70))))))))
(assert
 (let (($x22 (= dst.class (_ bv0 2))))
(let (($x639 (= src.class (_ bv0 2))))
(or src.invalid dst.invalid (and (distinct src.class dst.class) true) (and $x639 $x22 (and (distinct src.value dst.value) true))))))
(check-sat)
