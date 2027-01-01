; Wasm translation wasm32-js llvm @_CN6corpus10cellSelectHCNY_4CellIiEbi cellSelect
; class 0 return, 1 arithmetic, 2 overflow, 3 incomplete
(set-logic QF_UFBV)
; benchmark generated from python API
(set-info :status unknown)
(declare-fun arg0.base () (_ BitVec 32))
(declare-fun arg1 () (_ BitVec 1))
(declare-fun src.class () (_ BitVec 2))
(declare-fun arg2 () (_ BitVec 32))
(declare-fun arg0.image () (_ BitVec 96))
(declare-fun src.value () (_ BitVec 32))
(declare-fun src.invalid () Bool)
(declare-fun dst.class () (_ BitVec 2))
(declare-fun dst.value () (_ BitVec 32))
(declare-fun dst.invalid () Bool)
(assert
 (and (distinct arg0.base (_ bv0 32)) true))
(assert
 (= (bvand arg0.base (_ bv7 32)) (_ bv0 32)))
(assert
 (bvule arg0.base (_ bv4294967284 32)))
(assert
 (let (($x216 (= arg1 (_ bv1 1))))
 (let ((?x105 (ite $x216 (_ bv0 2) (ite (not $x216) (_ bv0 2) (_ bv3 2)))))
 (= src.class ?x105))))
(assert
 (let ((?x165 ((_ extract 95 64) arg0.image)))
 (let (($x216 (= arg1 (_ bv1 1))))
 (let ((?x87 (ite $x216 ?x165 (ite (not $x216) arg2 (_ bv0 32)))))
 (= src.value ?x87)))))
(assert
 (= src.invalid (or (= src.class (_ bv3 2)))))
(assert
 (let (($x216 (= arg1 (_ bv1 1))))
 (let ((?x105 (ite $x216 (_ bv0 2) (ite (not $x216) (_ bv0 2) (_ bv3 2)))))
 (= dst.class ?x105))))
(assert
 (let ((?x165 ((_ extract 95 64) arg0.image)))
 (let (($x216 (= arg1 (_ bv1 1))))
 (let ((?x87 (ite $x216 ?x165 (ite (not $x216) arg2 (_ bv0 32)))))
 (= dst.value ?x87)))))
(assert
 (let (($x216 (= arg1 (_ bv1 1))))
 (let (($x34 (and $x216 false)))
 (let (($x223 (and $x216 (and (distinct (bvand (bvadd arg0.base (_ bv8 32)) (_ bv0 32)) (_ bv0 32)) true))))
 (let (($x77 (and $x216 (bvult (bvadd arg0.base (_ bv8 32)) arg0.base))))
 (let (($x76 (not $x216)))
 (let (($x56 (and $x76 false)))
 (let (($x282 (= dst.class (_ bv3 2))))
 (let (($x277 (or $x282 $x56 $x56 $x56 $x56 $x56 $x56 $x56 $x56 $x34 $x34 $x34 $x34 $x77 $x223 $x34 $x34 $x34 $x34 $x34 $x34 $x34 $x34)))
 (= dst.invalid $x277))))))))))
(assert
 (let (($x124 (= dst.class (_ bv0 2))))
(let (($x281 (= src.class (_ bv0 2))))
(or src.invalid dst.invalid (and (distinct src.class dst.class) true) (and $x281 $x124 (and (distinct src.value dst.value) true))))))
(check-sat)
