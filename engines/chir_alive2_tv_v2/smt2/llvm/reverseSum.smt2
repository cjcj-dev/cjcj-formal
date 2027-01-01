; CHIR translation llvm @_CN6corpus10reverseSumHl reverseSum
; class 0 return, 1 arithmetic, 2 overflow, 3 incomplete
(set-logic QF_BV)
; benchmark generated from python API
(set-info :status unknown)
(declare-fun src.class () (_ BitVec 2))
(declare-fun arg0 () (_ BitVec 64))
(declare-fun src.value () (_ BitVec 64))
(declare-fun src.invalid () Bool)
(declare-fun dst.class () (_ BitVec 2))
(declare-fun dst.value () (_ BitVec 64))
(declare-fun dst.invalid () Bool)
(assert
 (let ((?x318 (ite true (_ bv0 2) (_ bv3 2))))
 (= src.class ?x318)))
(assert
 (let ((?x186 (bvsub (_ bv6 64) (_ bv1 64))))
 (let ((?x115 (bvsub ?x186 (_ bv1 64))))
 (let ((?x563 (bvsub ?x115 (_ bv1 64))))
 (let ((?x581 (bvsub ?x563 (_ bv1 64))))
 (let ((?x137 (bvsub ?x581 (_ bv1 64))))
 (let ((?x37 (bvadd (bvadd (bvadd arg0 (bvxor arg0 (_ bv6 64))) (bvxor arg0 ?x186)) (bvxor arg0 ?x115))))
 (let ((?x394 (bvadd (bvadd (bvadd ?x37 (bvxor arg0 ?x563)) (bvxor arg0 ?x581)) (bvxor arg0 ?x137))))
 (let ((?x363 (ite true ?x394 (_ bv0 64))))
 (= src.value ?x363))))))))))
(assert
 (= src.invalid (or (= src.class (_ bv3 2)))))
(assert
 (let ((?x318 (ite true (_ bv0 2) (_ bv3 2))))
 (= dst.class ?x318)))
(assert
 (let ((?x186 (bvsub (_ bv6 64) (_ bv1 64))))
 (let ((?x115 (bvsub ?x186 (_ bv1 64))))
 (let ((?x563 (bvsub ?x115 (_ bv1 64))))
 (let ((?x581 (bvsub ?x563 (_ bv1 64))))
 (let ((?x137 (bvsub ?x581 (_ bv1 64))))
 (let ((?x37 (bvadd (bvadd (bvadd arg0 (bvxor arg0 (_ bv6 64))) (bvxor arg0 ?x186)) (bvxor arg0 ?x115))))
 (let ((?x394 (bvadd (bvadd (bvadd ?x37 (bvxor arg0 ?x563)) (bvxor arg0 ?x581)) (bvxor arg0 ?x137))))
 (let ((?x363 (ite true ?x394 (_ bv0 64))))
 (= dst.value ?x363))))))))))
(assert
 (let (($x545 (and true false)))
 (let (($x602 (= dst.class (_ bv3 2))))
 (let (($x448 (or $x602 $x545 $x545 $x545 $x545 $x545 $x545 $x545 $x545 $x545 $x545 $x545 $x545 $x545 $x545 $x545 $x545 $x545 $x545 $x545 $x545 $x545 $x545 $x545 $x545 $x545 $x545 $x545 $x545 $x545 $x545)))
 (= dst.invalid $x448)))))
(assert
 (let (($x127 (= dst.class (_ bv0 2))))
(let (($x412 (= src.class (_ bv0 2))))
(or src.invalid dst.invalid (and (distinct src.class dst.class) true) (and $x412 $x127 (and (distinct src.value dst.value) true))))))
(check-sat)
