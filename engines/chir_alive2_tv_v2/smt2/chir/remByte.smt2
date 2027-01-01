; CHIR translation chir @_CN6corpus7remByteHhh remByte
; class 0 return, 1 arithmetic, 2 overflow, 3 incomplete
(set-logic QF_BV)
; benchmark generated from python API
(set-info :status unknown)
(declare-fun arg1 () (_ BitVec 8))
(declare-fun src.class () (_ BitVec 2))
(declare-fun arg0 () (_ BitVec 8))
(declare-fun src.value () (_ BitVec 8))
(declare-fun src.invalid () Bool)
(declare-fun dst.class () (_ BitVec 2))
(declare-fun dst.value () (_ BitVec 8))
(declare-fun dst.invalid () Bool)
(assert
 (let (($x164 (= arg1 (_ bv0 8))))
 (let (($x273 (not $x164)))
 (let (($x127 (and true $x273)))
 (let ((?x608 (ite $x127 (_ bv0 2) (ite (and true $x164) (_ bv1 2) (_ bv3 2)))))
 (= src.class ?x608))))))
(assert
 (let ((?x102 (bvurem arg0 arg1)))
 (let (($x164 (= arg1 (_ bv0 8))))
 (let (($x273 (not $x164)))
 (let (($x127 (and true $x273)))
 (let ((?x115 (ite $x127 ?x102 (_ bv0 8))))
 (= src.value ?x115)))))))
(assert
 (= src.invalid (or (= src.class (_ bv3 2)))))
(assert
 (let (($x164 (= arg1 (_ bv0 8))))
 (let (($x273 (not $x164)))
 (let (($x127 (and true $x273)))
 (let ((?x608 (ite $x127 (_ bv0 2) (ite (and true $x164) (_ bv1 2) (_ bv3 2)))))
 (= dst.class ?x608))))))
(assert
 (let ((?x102 (bvurem arg0 arg1)))
 (let (($x164 (= arg1 (_ bv0 8))))
 (let (($x273 (not $x164)))
 (let (($x127 (and true $x273)))
 (let ((?x115 (ite $x127 ?x102 (_ bv0 8))))
 (= dst.value ?x115)))))))
(assert
 (= dst.invalid (or (= dst.class (_ bv3 2)))))
(assert
 (let (($x547 (= dst.class (_ bv0 2))))
(let (($x261 (= src.class (_ bv0 2))))
(or src.invalid dst.invalid (and (distinct src.class dst.class) true) (and $x261 $x547 (and (distinct src.value dst.value) true))))))
(check-sat)
