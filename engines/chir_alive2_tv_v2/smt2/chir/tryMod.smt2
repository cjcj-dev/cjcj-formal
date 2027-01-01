; CHIR translation chir @_CN6corpus6tryModHss tryMod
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
 (let (($x37 (= arg1 (_ bv0 16))))
 (let ((?x405 (ite $x37 (_ bv0 2) (ite (not $x37) (_ bv0 2) (_ bv3 2)))))
 (= src.class ?x405))))
(assert
 (let ((?x460 (bvxor (_ bv65533 16) (_ bv31 16))))
 (let (($x37 (= arg1 (_ bv0 16))))
 (let ((?x776 (ite $x37 ?x460 (ite (not $x37) (bvxor (bvsrem arg0 arg1) (_ bv31 16)) (_ bv0 16)))))
 (= src.value ?x776)))))
(assert
 (= src.invalid (or (= src.class (_ bv3 2)))))
(assert
 (let (($x37 (= arg1 (_ bv0 16))))
 (let ((?x405 (ite $x37 (_ bv0 2) (ite (not $x37) (_ bv0 2) (_ bv3 2)))))
 (= dst.class ?x405))))
(assert
 (let ((?x460 (bvxor (_ bv65533 16) (_ bv31 16))))
 (let (($x37 (= arg1 (_ bv0 16))))
 (let ((?x776 (ite $x37 ?x460 (ite (not $x37) (bvxor (bvsrem arg0 arg1) (_ bv31 16)) (_ bv0 16)))))
 (= dst.value ?x776)))))
(assert
 (= dst.invalid (or (= dst.class (_ bv3 2)))))
(assert
 (let (($x586 (= dst.class (_ bv0 2))))
(let (($x652 (= src.class (_ bv0 2))))
(or src.invalid dst.invalid (and (distinct src.class dst.class) true) (and $x652 $x586 (and (distinct src.value dst.value) true))))))
(check-sat)
