; Wasm translation wasm32-js llvm @_CN6corpus9strideMixHi strideMix
; class 0 return, 1 arithmetic, 2 overflow, 3 incomplete
(set-logic QF_UFBV)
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
 (let (($x1606 (and true (bvuge (_ bv1 64) (_ bv32 64)))))
 (let ((?x1584 (ite $x1606 (_ bv1 2) (ite $x1606 (_ bv1 2) (ite $x1606 (_ bv1 2) (ite $x1606 (_ bv1 2) (ite $x1606 (_ bv1 2) (_ bv3 2))))))))
 (let ((?x719 (ite true (_ bv0 2) ?x1584)))
 (= src.class ?x719)))))
(assert
 (let ((?x760 (bvadd (_ bv1 32) (_ bv2 32))))
 (let ((?x1045 (bvadd ?x760 (_ bv2 32))))
 (let ((?x461 (bvadd ?x1045 (_ bv2 32))))
 (let ((?x692 (bvadd ?x461 (_ bv2 32))))
 (let ((?x891 ((_ extract 31 0) (_ bv1 64))))
 (let ((?x594 (bvshl (bvxor (bvshl (bvxor (bvshl arg0 ?x891) (_ bv1 32)) ?x891) ?x760) ?x891)))
 (let ((?x1242 (bvxor (bvshl (bvxor (bvshl (bvxor ?x594 ?x1045) ?x891) ?x461) ?x891) ?x692)))
 (let ((?x564 (ite true ?x1242 (_ bv0 32))))
 (= src.value ?x564))))))))))
(assert
 (= src.invalid (or (= src.class (_ bv3 2)))))
(assert
 (let ((?x1161 (ite true (_ bv0 2) (_ bv3 2))))
 (= dst.class ?x1161)))
(assert
 (let ((?x760 (bvadd (_ bv1 32) (_ bv2 32))))
 (let ((?x1045 (bvadd ?x760 (_ bv2 32))))
 (let ((?x461 (bvadd ?x1045 (_ bv2 32))))
 (let ((?x692 (bvadd ?x461 (_ bv2 32))))
 (let ((?x1085 (bvshl (bvxor (bvshl (bvxor (bvshl arg0 (_ bv1 32)) (_ bv1 32)) (_ bv1 32)) ?x760) (_ bv1 32))))
 (let ((?x1169 (bvxor (bvshl (bvxor (bvshl (bvxor ?x1085 ?x1045) (_ bv1 32)) ?x461) (_ bv1 32)) ?x692)))
 (let ((?x1146 (ite true ?x1169 (_ bv0 32))))
 (= dst.value ?x1146)))))))))
(assert
 (let (($x365 (and true false)))
 (let (($x1291 (and true (bvuge (_ bv1 32) (_ bv32 32)))))
 (let (($x745 (= dst.class (_ bv3 2))))
 (let (($x803 (or $x745 $x365 $x365 $x365 $x365 $x365 $x365 $x365 $x365 $x1291 $x365 $x365 $x365 $x365 $x365 $x365 $x365 $x365 $x1291 $x365 $x365 $x365 $x365 $x365 $x365 $x365 $x365 $x1291 $x365 $x365 $x365 $x365 $x365 $x365 $x365 $x365 $x1291 $x365 $x365 $x365 $x365 $x365 $x365 $x365 $x365 $x1291 $x365 $x365 $x365 $x365 $x365 $x365 $x365 $x365 $x365 $x365 $x365 $x365)))
 (= dst.invalid $x803))))))
(assert
 (let (($x1079 (= dst.class (_ bv0 2))))
(let (($x1340 (= src.class (_ bv0 2))))
(or src.invalid dst.invalid (and (distinct src.class dst.class) true) (and $x1340 $x1079 (and (distinct src.value dst.value) true))))))
(check-sat)
