; CHIR translation llvm @_CN6corpus9strideMixHi iv_inclusive
; class 0 return, 1 arithmetic, 2 overflow, 3 incomplete
(set-logic QF_BV)
; benchmark generated from python API
(set-info :status unknown)
(declare-fun src.class () (_ BitVec 2))
(declare-fun arg0 () (_ BitVec 32))
(declare-fun src.value () (_ BitVec 32))
(declare-fun src.invalid () Bool)
(declare-fun dst.class () (_ BitVec 2))
(declare-fun dst.value () (_ BitVec 32))
(declare-fun dst.invalid () Bool)
(assert
 (let (($x777 (and true (bvuge (_ bv1 64) (_ bv32 64)))))
 (let ((?x711 (ite $x777 (_ bv1 2) (ite $x777 (_ bv1 2) (ite $x777 (_ bv1 2) (ite $x777 (_ bv1 2) (ite $x777 (_ bv1 2) (_ bv3 2))))))))
 (let ((?x531 (ite true (_ bv0 2) ?x711)))
 (= src.class ?x531)))))
(assert
 (let ((?x765 (bvadd (_ bv1 32) (_ bv2 32))))
 (let ((?x444 (bvadd ?x765 (_ bv2 32))))
 (let ((?x436 (bvadd ?x444 (_ bv2 32))))
 (let ((?x657 (bvadd ?x436 (_ bv2 32))))
 (let ((?x697 ((_ extract 31 0) (_ bv1 64))))
 (let ((?x280 (bvshl (bvxor (bvshl (bvxor (bvshl arg0 ?x697) (_ bv1 32)) ?x697) ?x765) ?x697)))
 (let ((?x555 (bvxor (bvshl (bvxor (bvshl (bvxor ?x280 ?x444) ?x697) ?x436) ?x697) ?x657)))
 (let ((?x576 (ite true ?x555 (_ bv0 32))))
 (= src.value ?x576))))))))))
(assert
 (= src.invalid (or (= src.class (_ bv3 2)))))
(assert
 (let ((?x827 (ite true (_ bv0 2) (_ bv3 2))))
 (= dst.class ?x827)))
(assert
 (let ((?x765 (bvadd (_ bv1 32) (_ bv2 32))))
 (let ((?x444 (bvadd ?x765 (_ bv2 32))))
 (let ((?x436 (bvadd ?x444 (_ bv2 32))))
 (let ((?x318 (bvshl (bvxor (bvshl (bvxor (bvshl arg0 (_ bv1 32)) (_ bv1 32)) (_ bv1 32)) ?x765) (_ bv1 32))))
 (let ((?x761 (bvxor (bvshl (bvxor ?x318 ?x444) (_ bv1 32)) ?x436)))
 (let ((?x828 (ite true ?x761 (_ bv0 32))))
 (= dst.value ?x828))))))))
(assert
 (let (($x494 (and true false)))
 (let (($x527 (and true (bvuge (_ bv1 32) (_ bv32 32)))))
 (let (($x622 (= dst.class (_ bv3 2))))
 (let (($x503 (or $x622 $x494 $x494 $x494 $x494 $x527 $x494 $x494 $x494 $x494 $x527 $x494 $x494 $x494 $x494 $x527 $x494 $x494 $x494 $x494 $x527 $x494 $x494 $x494 $x494 $x494 $x494)))
 (= dst.invalid $x503))))))
(assert
 (let (($x766 (= dst.class (_ bv0 2))))
 (let (($x856 (= src.class (_ bv0 2))))
 (or src.invalid dst.invalid (and (distinct src.class dst.class) true) (and $x856 $x766 (and (distinct src.value dst.value) true))))))
(assert
 (not src.invalid))
(assert
 (and (distinct dst.class (_ bv3 2)) true))
(check-sat)
(get-model)
