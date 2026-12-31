; Wave 32 wasm32-js llvm @_CN4wave9strideMixHi loop_stride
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
 (let ((?x686 (ite $x1110 (_ bv1 2) (ite $x1110 (_ bv1 2) (ite $x1110 (_ bv1 2) (ite $x1110 (_ bv1 2) (ite $x1110 (_ bv1 2) (_ bv3 2))))))))
 (let ((?x804 (ite true (_ bv0 2) ?x686)))
 (= src.class ?x804)))))
(assert
 (let ((?x758 (bvadd (_ bv1 32) (_ bv2 32))))
 (let ((?x1925 (bvadd ?x758 (_ bv2 32))))
 (let ((?x617 (bvadd ?x1925 (_ bv2 32))))
 (let ((?x1156 (bvadd ?x617 (_ bv2 32))))
 (let ((?x769 ((_ extract 31 0) (_ bv1 64))))
 (let ((?x624 (bvshl (bvxor (bvshl (bvxor (bvshl arg0 ?x769) (_ bv1 32)) ?x769) ?x758) ?x769)))
 (let ((?x1013 (bvxor (bvshl (bvxor (bvshl (bvxor ?x624 ?x1925) ?x769) ?x617) ?x769) ?x1156)))
 (let ((?x612 (ite true ?x1013 (_ bv0 32))))
 (= src.value ?x612))))))))))
(assert
 (= src.invalid (or (= src.class (_ bv3 2)))))
(assert
 (let ((?x996 (ite true (_ bv0 2) (_ bv3 2))))
 (= dst.class ?x996)))
(assert
 (let ((?x758 (bvadd (_ bv1 32) (_ bv2 32))))
 (let ((?x1925 (bvadd ?x758 (_ bv2 32))))
 (let ((?x617 (bvadd ?x1925 (_ bv2 32))))
 (let ((?x1090 (bvshl (bvxor (bvshl (bvxor (bvshl arg0 (_ bv1 32)) (_ bv1 32)) (_ bv1 32)) ?x758) (_ bv1 32))))
 (let ((?x307 (bvxor (bvshl (bvxor ?x1090 ?x1925) (_ bv1 32)) ?x617)))
 (let ((?x412 (ite true ?x307 (_ bv0 32))))
 (= dst.value ?x412))))))))
(assert
 (let (($x365 (and true false)))
 (let (($x1169 (and true (bvuge (_ bv1 32) (_ bv32 32)))))
 (let (($x1067 (= dst.class (_ bv3 2))))
 (let (($x701 (or $x1067 $x365 $x365 $x365 $x365 $x365 $x365 $x365 $x365 $x1169 $x365 $x365 $x365 $x365 $x365 $x365 $x365 $x365 $x1169 $x365 $x365 $x365 $x365 $x365 $x365 $x365 $x365 $x1169 $x365 $x365 $x365 $x365 $x365 $x365 $x365 $x365 $x1169 $x365 $x365 $x365 $x365 $x365 $x365 $x365 $x365 $x365 $x365 $x365 $x365)))
 (= dst.invalid $x701))))))
(assert
 (let (($x1083 (= dst.class (_ bv0 2))))
 (let (($x361 (= src.class (_ bv0 2))))
 (or src.invalid dst.invalid (and (distinct src.class dst.class) true) (and $x361 $x1083 (and (distinct src.value dst.value) true))))))
(assert
 (not src.invalid))
(assert
 (and (distinct dst.class (_ bv3 2)) true))
(check-sat)
(get-model)
