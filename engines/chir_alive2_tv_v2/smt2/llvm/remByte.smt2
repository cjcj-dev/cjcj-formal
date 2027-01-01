; CHIR translation llvm @_CN6corpus7remByteHhh remByte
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
 (let ((?x547 (ite $x127 (_ bv0 2) (ite (and true $x164) (_ bv1 2) (_ bv3 2)))))
 (= src.class ?x547))))))
(assert
 (let ((?x102 (bvurem arg0 arg1)))
 (let (($x164 (= arg1 (_ bv0 8))))
 (let (($x273 (not $x164)))
 (let (($x127 (and true $x273)))
 (let ((?x330 (ite $x127 ?x102 (_ bv0 8))))
 (= src.value ?x330)))))))
(assert
 (= src.invalid (or (= src.class (_ bv3 2)))))
(assert
 (let (($x164 (= arg1 (_ bv0 8))))
 (let ((?x507 (ite $x164 (_ bv1 2) (ite (not $x164) (_ bv0 2) (_ bv3 2)))))
 (= dst.class ?x507))))
(assert
 (let ((?x102 (bvurem arg0 arg1)))
 (let (($x164 (= arg1 (_ bv0 8))))
 (let (($x273 (not $x164)))
 (let ((?x375 (ite $x273 ?x102 (_ bv0 8))))
 (= dst.value ?x375))))))
(assert
 (let (($x164 (= arg1 (_ bv0 8))))
 (let (($x273 (not $x164)))
 (let (($x340 (and $x273 false)))
 (let (($x153 (and $x273 $x164)))
 (let (($x654 (= dst.class (_ bv3 2))))
 (= dst.invalid (or $x654 $x153 $x340 $x340))))))))
(assert
 (let (($x248 (= dst.class (_ bv0 2))))
(let (($x149 (= src.class (_ bv0 2))))
(or src.invalid dst.invalid (and (distinct src.class dst.class) true) (and $x149 $x248 (and (distinct src.value dst.value) true))))))
(check-sat)
