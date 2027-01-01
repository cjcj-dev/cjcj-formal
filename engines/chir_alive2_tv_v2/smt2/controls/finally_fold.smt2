; CHIR translation chir @_CN6corpus9tryReturnHii finally_fold
; class 0 return, 1 arithmetic, 2 overflow, 3 incomplete
(set-logic QF_BV)
; benchmark generated from python API
(set-info :status unknown)
(declare-fun arg1 () (_ BitVec 32))
(declare-fun src.class () (_ BitVec 2))
(declare-fun arg0 () (_ BitVec 32))
(declare-fun src.value () (_ BitVec 32))
(declare-fun src.invalid () Bool)
(declare-fun dst.class () (_ BitVec 2))
(declare-fun dst.value () (_ BitVec 32))
(declare-fun dst.invalid () Bool)
(assert
 (let (($x431 (= arg1 (_ bv0 32))))
 (let ((?x773 (ite $x431 (_ bv0 2) (ite (not $x431) (_ bv0 2) (_ bv3 2)))))
 (= src.class ?x773))))
(assert
 (let ((?x653 (bvsdiv arg0 arg1)))
 (let (($x431 (= arg1 (_ bv0 32))))
 (let (($x102 (not $x431)))
 (let ((?x182 (ite $x102 ?x653 (_ bv0 32))))
 (let ((?x144 (bvadd (_ bv2 32) (_ bv3 32))))
 (let ((?x20 (ite $x431 ?x144 ?x182)))
 (= src.value ?x20))))))))
(assert
 (= src.invalid (or (= src.class (_ bv3 2)))))
(assert
 (let (($x431 (= arg1 (_ bv0 32))))
 (let ((?x773 (ite $x431 (_ bv0 2) (ite (not $x431) (_ bv0 2) (_ bv3 2)))))
 (= dst.class ?x773))))
(assert
 (let ((?x653 (bvsdiv arg0 arg1)))
 (let (($x431 (= arg1 (_ bv0 32))))
 (let (($x102 (not $x431)))
 (let ((?x182 (ite $x102 ?x653 (_ bv0 32))))
 (let ((?x305 (ite $x431 (_ bv4 32) ?x182)))
 (= dst.value ?x305)))))))
(assert
 (= dst.invalid (or (= dst.class (_ bv3 2)))))
(assert
 (let (($x668 (= dst.class (_ bv0 2))))
 (let (($x352 (= src.class (_ bv0 2))))
 (or src.invalid dst.invalid (and (distinct src.class dst.class) true) (and $x352 $x668 (and (distinct src.value dst.value) true))))))
(assert
 (not src.invalid))
(assert
 (and (distinct dst.class (_ bv3 2)) true))
(check-sat)
(get-model)
