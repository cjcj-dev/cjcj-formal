; CHIR translation chir @_CN6corpus8leftMaskHhj mask_fold
; class 0 return, 1 arithmetic, 2 overflow, 3 incomplete
(set-logic QF_BV)
; benchmark generated from python API
(set-info :status unknown)
(declare-fun arg1 () (_ BitVec 32))
(declare-fun src.class () (_ BitVec 2))
(declare-fun arg0 () (_ BitVec 8))
(declare-fun src.value () (_ BitVec 8))
(declare-fun src.invalid () Bool)
(declare-fun dst.class () (_ BitVec 2))
(declare-fun dst.value () (_ BitVec 8))
(declare-fun dst.invalid () Bool)
(assert
 (let (($x301 (and true (not (bvuge (bvand arg1 (_ bv7 32)) (_ bv8 32))))))
 (let ((?x422 (ite $x301 (_ bv0 2) (ite (and true (bvuge (bvand arg1 (_ bv7 32)) (_ bv8 32))) (_ bv1 2) (_ bv3 2)))))
 (= src.class ?x422))))
(assert
 (let ((?x305 (bvand arg1 (_ bv7 32))))
 (let ((?x342 ((_ extract 7 0) ?x305)))
 (let ((?x417 (bvshl arg0 ?x342)))
 (let (($x301 (and true (not (bvuge ?x305 (_ bv8 32))))))
 (let ((?x400 (ite $x301 ?x417 (_ bv0 8))))
 (= src.value ?x400)))))))
(assert
 (= src.invalid (or (= src.class (_ bv3 2)))))
(assert
 (let (($x496 (and true (not (bvuge (bvand arg1 (_ bv15 32)) (_ bv8 32))))))
 (let ((?x544 (ite $x496 (_ bv0 2) (ite (and true (bvuge (bvand arg1 (_ bv15 32)) (_ bv8 32))) (_ bv1 2) (_ bv3 2)))))
 (= dst.class ?x544))))
(assert
 (let ((?x312 (bvshl arg0 ((_ extract 7 0) (bvand arg1 (_ bv15 32))))))
 (let (($x496 (and true (not (bvuge (bvand arg1 (_ bv15 32)) (_ bv8 32))))))
 (let ((?x332 (ite $x496 ?x312 (_ bv0 8))))
 (= dst.value ?x332)))))
(assert
 (= dst.invalid (or (= dst.class (_ bv3 2)))))
(assert
 (let (($x37 (= dst.class (_ bv0 2))))
 (let (($x495 (= src.class (_ bv0 2))))
 (or src.invalid dst.invalid (and (distinct src.class dst.class) true) (and $x495 $x37 (and (distinct src.value dst.value) true))))))
(assert
 (not src.invalid))
(assert
 (and (distinct dst.class (_ bv3 2)) true))
(check-sat)
(get-model)
