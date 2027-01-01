; CHIR translation chir @_CN6corpus7tryQuotHii tryQuot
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
 (let ((?x276 (ite $x431 (_ bv0 2) (ite (not $x431) (_ bv0 2) (_ bv3 2)))))
 (= src.class ?x276))))
(assert
 (let ((?x367 (bvadd (_ bv5 32) (_ bv7 32))))
 (let (($x431 (= arg1 (_ bv0 32))))
 (let ((?x570 (ite $x431 ?x367 (ite (not $x431) (bvadd (bvsdiv arg0 arg1) (_ bv7 32)) (_ bv0 32)))))
 (= src.value ?x570)))))
(assert
 (= src.invalid (or (= src.class (_ bv3 2)))))
(assert
 (let (($x431 (= arg1 (_ bv0 32))))
 (let ((?x276 (ite $x431 (_ bv0 2) (ite (not $x431) (_ bv0 2) (_ bv3 2)))))
 (= dst.class ?x276))))
(assert
 (let ((?x367 (bvadd (_ bv5 32) (_ bv7 32))))
 (let (($x431 (= arg1 (_ bv0 32))))
 (let ((?x570 (ite $x431 ?x367 (ite (not $x431) (bvadd (bvsdiv arg0 arg1) (_ bv7 32)) (_ bv0 32)))))
 (= dst.value ?x570)))))
(assert
 (= dst.invalid (or (= dst.class (_ bv3 2)))))
(assert
 (let (($x404 (= dst.class (_ bv0 2))))
(let (($x956 (= src.class (_ bv0 2))))
(or src.invalid dst.invalid (and (distinct src.class dst.class) true) (and $x956 $x404 (and (distinct src.value dst.value) true))))))
(check-sat)
