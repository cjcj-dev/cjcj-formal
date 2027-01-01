; CHIR translation chir @_CN6corpus9strideMixHi loop_stride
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
 (let ((?x709 (ite $x777 (_ bv1 2) (ite $x777 (_ bv1 2) (ite $x777 (_ bv1 2) (_ bv3 2))))))
 (let ((?x710 (ite true (_ bv0 2) (ite $x777 (_ bv1 2) (ite $x777 (_ bv1 2) ?x709)))))
 (= src.class ?x710)))))
(assert
 (let ((?x765 (bvadd (_ bv1 32) (_ bv2 32))))
 (let ((?x444 (bvadd ?x765 (_ bv2 32))))
 (let ((?x436 (bvadd ?x444 (_ bv2 32))))
 (let ((?x657 (bvadd ?x436 (_ bv2 32))))
 (let ((?x697 ((_ extract 31 0) (_ bv1 64))))
 (let ((?x280 (bvshl (bvxor (bvshl (bvxor (bvshl arg0 ?x697) (_ bv1 32)) ?x697) ?x765) ?x697)))
 (let ((?x555 (bvxor (bvshl (bvxor (bvshl (bvxor ?x280 ?x444) ?x697) ?x436) ?x697) ?x657)))
 (let ((?x441 (ite true ?x555 (_ bv0 32))))
 (= src.value ?x441))))))))))
(assert
 (= src.invalid (or (= src.class (_ bv3 2)))))
(assert
 (let (($x777 (and true (bvuge (_ bv1 64) (_ bv32 64)))))
 (let ((?x709 (ite $x777 (_ bv1 2) (ite $x777 (_ bv1 2) (ite $x777 (_ bv1 2) (_ bv3 2))))))
 (let ((?x19 (ite true (_ bv0 2) ?x709)))
 (= dst.class ?x19)))))
(assert
 (let ((?x541 (bvadd (_ bv1 32) (_ bv3 32))))
 (let ((?x585 (bvadd ?x541 (_ bv3 32))))
 (let ((?x697 ((_ extract 31 0) (_ bv1 64))))
 (let ((?x229 (bvshl (bvxor (bvshl (bvxor (bvshl arg0 ?x697) (_ bv1 32)) ?x697) ?x541) ?x697)))
 (let ((?x680 (bvxor ?x229 ?x585)))
 (let ((?x696 (ite true ?x680 (_ bv0 32))))
 (= dst.value ?x696))))))))
(assert
 (= dst.invalid (or (= dst.class (_ bv3 2)))))
(assert
 (let (($x711 (= dst.class (_ bv0 2))))
 (let (($x279 (= src.class (_ bv0 2))))
 (or src.invalid dst.invalid (and (distinct src.class dst.class) true) (and $x279 $x711 (and (distinct src.value dst.value) true))))))
(assert
 (not src.invalid))
(assert
 (and (distinct dst.class (_ bv3 2)) true))
(check-sat)
(get-model)
