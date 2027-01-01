; CHIR translation chir @_CN6corpus11tryUnsignedHjj skip_handler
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
 (let (($x394 (= arg1 (_ bv0 32))))
 (let (($x37 (not $x394)))
 (let ((?x431 (ite $x37 (_ bv0 2) (_ bv3 2))))
 (let ((?x867 (ite $x394 (_ bv0 2) ?x431)))
 (= src.class ?x867))))))
(assert
 (let ((?x302 (bvadd (bvudiv arg0 arg1) arg0)))
 (let (($x394 (= arg1 (_ bv0 32))))
 (let (($x37 (not $x394)))
 (let ((?x12 (ite $x37 ?x302 (_ bv0 32))))
 (let ((?x166 (bvadd (_ bv0 32) arg0)))
 (let ((?x661 (ite $x394 ?x166 ?x12)))
 (= src.value ?x661))))))))
(assert
 (= src.invalid (or (= src.class (_ bv3 2)))))
(assert
 (let (($x394 (= arg1 (_ bv0 32))))
 (let (($x37 (not $x394)))
 (let ((?x431 (ite $x37 (_ bv0 2) (_ bv3 2))))
 (let ((?x273 (ite $x394 (_ bv1 2) ?x431)))
 (= dst.class ?x273))))))
(assert
 (let ((?x302 (bvadd (bvudiv arg0 arg1) arg0)))
 (let (($x394 (= arg1 (_ bv0 32))))
 (let (($x37 (not $x394)))
 (let ((?x12 (ite $x37 ?x302 (_ bv0 32))))
 (= dst.value ?x12))))))
(assert
 (= dst.invalid (or (= dst.class (_ bv3 2)))))
(assert
 (let (($x959 (= dst.class (_ bv0 2))))
 (let (($x404 (= src.class (_ bv0 2))))
 (or src.invalid dst.invalid (and (distinct src.class dst.class) true) (and $x404 $x959 (and (distinct src.value dst.value) true))))))
(assert
 (not src.invalid))
(assert
 (and (distinct dst.class (_ bv3 2)) true))
(check-sat)
(get-model)
