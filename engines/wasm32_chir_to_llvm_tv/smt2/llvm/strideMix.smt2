; Wave 32 wasm32-js llvm @_CN4wave9strideMixHi strideMix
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
 (let (($x1110 (and true (bvuge (_ bv1 64) (_ bv32 64)))))
 (let ((?x1340 (ite $x1110 (_ bv1 2) (ite $x1110 (_ bv1 2) (ite $x1110 (_ bv1 2) (ite $x1110 (_ bv1 2) (ite $x1110 (_ bv1 2) (_ bv3 2))))))))
 (let ((?x564 (ite true (_ bv0 2) ?x1340)))
 (= src.class ?x564)))))
(assert
 (let ((?x758 (bvadd (_ bv1 32) (_ bv2 32))))
 (let ((?x1925 (bvadd ?x758 (_ bv2 32))))
 (let ((?x617 (bvadd ?x1925 (_ bv2 32))))
 (let ((?x1156 (bvadd ?x617 (_ bv2 32))))
 (let ((?x769 ((_ extract 31 0) (_ bv1 64))))
 (let ((?x624 (bvshl (bvxor (bvshl (bvxor (bvshl arg0 ?x769) (_ bv1 32)) ?x769) ?x758) ?x769)))
 (let ((?x1013 (bvxor (bvshl (bvxor (bvshl (bvxor ?x624 ?x1925) ?x769) ?x617) ?x769) ?x1156)))
 (let ((?x1039 (ite true ?x1013 (_ bv0 32))))
 (= src.value ?x1039))))))))))
(assert
 (= src.invalid (or (= src.class (_ bv3 2)))))
(assert
 (let ((?x899 (ite true (_ bv0 2) (_ bv3 2))))
 (= dst.class ?x899)))
(assert
 (let ((?x758 (bvadd (_ bv1 32) (_ bv2 32))))
 (let ((?x1925 (bvadd ?x758 (_ bv2 32))))
 (let ((?x617 (bvadd ?x1925 (_ bv2 32))))
 (let ((?x1156 (bvadd ?x617 (_ bv2 32))))
 (let ((?x1090 (bvshl (bvxor (bvshl (bvxor (bvshl arg0 (_ bv1 32)) (_ bv1 32)) (_ bv1 32)) ?x758) (_ bv1 32))))
 (let ((?x404 (bvxor (bvshl (bvxor (bvshl (bvxor ?x1090 ?x1925) (_ bv1 32)) ?x617) (_ bv1 32)) ?x1156)))
 (let ((?x1403 (ite true ?x404 (_ bv0 32))))
 (= dst.value ?x1403)))))))))
(assert
 (let (($x365 (and true false)))
 (let (($x1169 (and true (bvuge (_ bv1 32) (_ bv32 32)))))
 (let (($x638 (= dst.class (_ bv3 2))))
 (let (($x361 (or $x638 $x365 $x365 $x365 $x365 $x365 $x365 $x365 $x365 $x1169 $x365 $x365 $x365 $x365 $x365 $x365 $x365 $x365 $x1169 $x365 $x365 $x365 $x365 $x365 $x365 $x365 $x365 $x1169 $x365 $x365 $x365 $x365 $x365 $x365 $x365 $x365 $x1169 $x365 $x365 $x365 $x365 $x365 $x365 $x365 $x365 $x1169 $x365 $x365 $x365 $x365 $x365 $x365 $x365 $x365 $x365 $x365 $x365 $x365)))
 (= dst.invalid $x361))))))
(assert
 (let (($x1088 (= dst.class (_ bv0 2))))
(let (($x1100 (= src.class (_ bv0 2))))
(or src.invalid dst.invalid (and (distinct src.class dst.class) true) (and $x1100 $x1088 (and (distinct src.value dst.value) true))))))
(check-sat)
