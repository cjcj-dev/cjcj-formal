; CHIR translation chir @_CN6corpus7tryLeftHil tryLeft
; class 0 return, 1 arithmetic, 2 overflow, 3 incomplete
(set-logic QF_BV)
; benchmark generated from python API
(set-info :status unknown)
(declare-fun arg1 () (_ BitVec 64))
(declare-fun src.class () (_ BitVec 2))
(declare-fun arg0 () (_ BitVec 32))
(declare-fun src.value () (_ BitVec 32))
(declare-fun src.invalid () Bool)
(declare-fun dst.class () (_ BitVec 2))
(declare-fun dst.value () (_ BitVec 32))
(declare-fun dst.invalid () Bool)
(assert
 (let (($x576 (or (not (= ((_ extract 63 6) arg1) (_ bv0 58))) (bvule (_ bv32 6) ((_ extract 5 0) arg1)))))
 (let (($x960 (not $x576)))
 (let ((?x390 (ite $x576 (_ bv0 2) (ite $x960 (_ bv0 2) (_ bv3 2)))))
 (= src.class ?x390)))))
(assert
 (let ((?x859 ((_ extract 31 0) arg1)))
 (let ((?x70 (bvshl arg0 ?x859)))
 (let ((?x532 (bvsub ?x70 (_ bv2 32))))
 (let (($x576 (or (not (= ((_ extract 63 6) arg1) (_ bv0 58))) (bvule (_ bv32 6) ((_ extract 5 0) arg1)))))
 (let (($x960 (not $x576)))
 (let ((?x669 (bvsub (_ bv4294967288 32) (_ bv2 32))))
 (let ((?x866 (ite $x576 ?x669 (ite $x960 ?x532 (_ bv0 32)))))
 (= src.value ?x866)))))))))
(assert
 (= src.invalid (or (= src.class (_ bv3 2)))))
(assert
 (let (($x576 (or (not (= ((_ extract 63 6) arg1) (_ bv0 58))) (bvule (_ bv32 6) ((_ extract 5 0) arg1)))))
 (let (($x960 (not $x576)))
 (let ((?x390 (ite $x576 (_ bv0 2) (ite $x960 (_ bv0 2) (_ bv3 2)))))
 (= dst.class ?x390)))))
(assert
 (let ((?x859 ((_ extract 31 0) arg1)))
 (let ((?x70 (bvshl arg0 ?x859)))
 (let ((?x532 (bvsub ?x70 (_ bv2 32))))
 (let (($x576 (or (not (= ((_ extract 63 6) arg1) (_ bv0 58))) (bvule (_ bv32 6) ((_ extract 5 0) arg1)))))
 (let (($x960 (not $x576)))
 (let ((?x669 (bvsub (_ bv4294967288 32) (_ bv2 32))))
 (let ((?x866 (ite $x576 ?x669 (ite $x960 ?x532 (_ bv0 32)))))
 (= dst.value ?x866)))))))))
(assert
 (= dst.invalid (or (= dst.class (_ bv3 2)))))
(assert
 (let (($x330 (= dst.class (_ bv0 2))))
(let (($x673 (= src.class (_ bv0 2))))
(or src.invalid dst.invalid (and (distinct src.class dst.class) true) (and $x673 $x330 (and (distinct src.value dst.value) true))))))
(check-sat)
