; CHIR translation chir @_CN6corpus7tryQuotHii catch_fallback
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
 (let ((?x555 (ite $x431 (_ bv0 2) (ite (not $x431) (_ bv0 2) (_ bv3 2)))))
 (= src.class ?x555))))
(assert
 (let ((?x35 (bvadd (bvsdiv arg0 arg1) (_ bv7 32))))
 (let (($x431 (= arg1 (_ bv0 32))))
 (let (($x102 (not $x431)))
 (let ((?x485 (ite $x102 ?x35 (_ bv0 32))))
 (let ((?x367 (bvadd (_ bv5 32) (_ bv7 32))))
 (let ((?x580 (ite $x431 ?x367 ?x485)))
 (= src.value ?x580))))))))
(assert
 (= src.invalid (or (= src.class (_ bv3 2)))))
(assert
 (let (($x431 (= arg1 (_ bv0 32))))
 (let ((?x555 (ite $x431 (_ bv0 2) (ite (not $x431) (_ bv0 2) (_ bv3 2)))))
 (= dst.class ?x555))))
(assert
 (let ((?x35 (bvadd (bvsdiv arg0 arg1) (_ bv7 32))))
 (let (($x431 (= arg1 (_ bv0 32))))
 (let (($x102 (not $x431)))
 (let ((?x485 (ite $x102 ?x35 (_ bv0 32))))
 (let ((?x737 (bvadd (_ bv6 32) (_ bv7 32))))
 (let ((?x752 (ite $x431 ?x737 ?x485)))
 (= dst.value ?x752))))))))
(assert
 (= dst.invalid (or (= dst.class (_ bv3 2)))))
(assert
 (let (($x404 (= dst.class (_ bv0 2))))
 (let (($x749 (= src.class (_ bv0 2))))
 (or src.invalid dst.invalid (and (distinct src.class dst.class) true) (and $x749 $x404 (and (distinct src.value dst.value) true))))))
(assert
 (not src.invalid))
(assert
 (and (distinct dst.class (_ bv3 2)) true))
(check-sat)
(get-model)
