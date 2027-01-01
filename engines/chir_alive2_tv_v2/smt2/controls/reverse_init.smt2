; CHIR translation chir @_CN6corpus10reverseSumHl reverse_init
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
 (let ((?x617 (ite true (_ bv0 2) (_ bv3 2))))
 (= src.class ?x617)))
(assert
 (let ((?x186 (bvsub (_ bv6 64) (_ bv1 64))))
 (let ((?x115 (bvsub ?x186 (_ bv1 64))))
 (let ((?x563 (bvsub ?x115 (_ bv1 64))))
 (let ((?x581 (bvsub ?x563 (_ bv1 64))))
 (let ((?x137 (bvsub ?x581 (_ bv1 64))))
 (let ((?x37 (bvadd (bvadd (bvadd arg0 (bvxor arg0 (_ bv6 64))) (bvxor arg0 ?x186)) (bvxor arg0 ?x115))))
 (let ((?x394 (bvadd (bvadd (bvadd ?x37 (bvxor arg0 ?x563)) (bvxor arg0 ?x581)) (bvxor arg0 ?x137))))
 (let ((?x10 (ite true ?x394 (_ bv0 64))))
 (= src.value ?x10))))))))))
(assert
 (= src.invalid (or (= src.class (_ bv3 2)))))
(assert
 (let ((?x617 (ite true (_ bv0 2) (_ bv3 2))))
 (= dst.class ?x617)))
(assert
 (let ((?x264 (bvsub (_ bv5 64) (_ bv1 64))))
 (let ((?x638 (bvsub ?x264 (_ bv1 64))))
 (let ((?x333 (bvsub ?x638 (_ bv1 64))))
 (let ((?x335 (bvsub ?x333 (_ bv1 64))))
 (let ((?x763 (bvadd (bvadd (bvadd arg0 (bvxor arg0 (_ bv5 64))) (bvxor arg0 ?x264)) (bvxor arg0 ?x638))))
 (let ((?x586 (bvadd (bvadd ?x763 (bvxor arg0 ?x333)) (bvxor arg0 ?x335))))
 (let ((?x536 (ite true ?x586 (_ bv0 64))))
 (= dst.value ?x536)))))))))
(assert
 (= dst.invalid (or (= dst.class (_ bv3 2)))))
(assert
 (let (($x648 (= dst.class (_ bv0 2))))
 (let (($x761 (= src.class (_ bv0 2))))
 (or src.invalid dst.invalid (and (distinct src.class dst.class) true) (and $x761 $x648 (and (distinct src.value dst.value) true))))))
(assert
 (not src.invalid))
(assert
 (and (distinct dst.class (_ bv3 2)) true))
(check-sat)
(get-model)
