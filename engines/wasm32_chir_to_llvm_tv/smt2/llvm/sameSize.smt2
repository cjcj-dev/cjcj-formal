; Wasm translation wasm32-js llvm @_CN6corpus8sameSizeHRNat6StringEY2_ sameSize
; class 0 return, 1 arithmetic, 2 overflow, 3 incomplete
(set-logic QF_UFBV)
; benchmark generated from python API
(set-info :status unknown)
(declare-fun arg0.base () (_ BitVec 32))
(declare-fun arg1.base () (_ BitVec 32))
(declare-fun src.class () (_ BitVec 2))
(declare-fun arg1.image () (_ BitVec 96))
(declare-fun arg0.image () (_ BitVec 96))
(declare-fun src.value () (_ BitVec 1))
(declare-fun src.invalid () Bool)
(declare-fun dst.class () (_ BitVec 2))
(declare-fun dst.value () (_ BitVec 1))
(declare-fun dst.invalid () Bool)
(assert
 (and (distinct arg0.base (_ bv0 32)) true))
(assert
 (= (bvand arg0.base (_ bv3 32)) (_ bv0 32)))
(assert
 (bvule arg0.base (_ bv4294967284 32)))
(assert
 (let (($x304 (bvult arg0.base arg1.base)))
 (let (($x406 (bvule arg1.base arg0.base)))
 (or (and $x406 (bvuge (bvsub arg0.base arg1.base) (_ bv12 32))) (and $x304 (bvuge (bvsub arg1.base arg0.base) (_ bv12 32)))))))
(assert
 (and (distinct arg1.base (_ bv0 32)) true))
(assert
 (= (bvand arg1.base (_ bv3 32)) (_ bv0 32)))
(assert
 (bvule arg1.base (_ bv4294967284 32)))
(assert
 (let ((?x1252 (ite true (_ bv0 2) (_ bv3 2))))
 (= src.class ?x1252)))
(assert
 (let (($x1006 (= ((_ zero_extend 32) ((_ extract 95 64) arg0.image)) ((_ zero_extend 32) ((_ extract 95 64) arg1.image)))))
 (let ((?x655 (ite $x1006 (_ bv1 1) (_ bv0 1))))
 (let ((?x1165 (ite true ?x655 (_ bv0 1))))
 (= src.value ?x1165)))))
(assert
 (= src.invalid (or (= src.class (_ bv3 2)))))
(assert
 (let ((?x1252 (ite true (_ bv0 2) (_ bv3 2))))
 (= dst.class ?x1252)))
(assert
 (let (($x1006 (= ((_ zero_extend 32) ((_ extract 95 64) arg0.image)) ((_ zero_extend 32) ((_ extract 95 64) arg1.image)))))
 (let ((?x655 (ite $x1006 (_ bv1 1) (_ bv0 1))))
 (let ((?x1165 (ite true ?x655 (_ bv0 1))))
 (= dst.value ?x1165)))))
(assert
 (let (($x101 (and true false)))
 (let (($x1063 (and (distinct (bvand (bvadd arg1.base (_ bv8 32)) (_ bv0 32)) (_ bv0 32)) true)))
 (let (($x1061 (and true $x1063)))
 (let (($x1062 (and true (bvult (bvadd arg1.base (_ bv8 32)) arg1.base))))
 (let (($x52 (and (distinct (bvand (bvadd arg0.base (_ bv8 32)) (_ bv0 32)) (_ bv0 32)) true)))
 (let (($x138 (and true $x52)))
 (let ((?x88 (bvadd arg0.base (_ bv8 32))))
 (let (($x97 (bvult ?x88 arg0.base)))
 (let (($x106 (and true $x97)))
 (let (($x1172 (= dst.class (_ bv3 2))))
 (let (($x412 (or $x1172 $x101 $x101 $x101 $x106 $x138 $x101 $x101 $x101 $x1062 $x1061 $x101 $x101 $x101 $x101)))
 (= dst.invalid $x412)))))))))))))
(assert
 (let (($x479 (= dst.class (_ bv0 2))))
(let (($x1166 (= src.class (_ bv0 2))))
(or src.invalid dst.invalid (and (distinct src.class dst.class) true) (and $x1166 $x479 (and (distinct src.value dst.value) true))))))
(check-sat)
