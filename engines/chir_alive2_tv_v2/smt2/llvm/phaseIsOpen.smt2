; CHIR translation llvm @_CN6corpus11phaseIsOpenHNNY_5PhaseE phaseIsOpen
; class 0 return, 1 arithmetic, 2 overflow, 3 incomplete
(set-logic QF_BV)
; benchmark generated from python API
(set-info :status unknown)
(declare-fun arg0 () (_ BitVec 32))
(declare-fun src.class () (_ BitVec 2))
(declare-fun src.value () (_ BitVec 1))
(declare-fun src.invalid () Bool)
(declare-fun dst.class () (_ BitVec 2))
(declare-fun dst.value () (_ BitVec 1))
(declare-fun dst.invalid () Bool)
(assert
 (bvult arg0 (_ bv4 32)))
(assert
 (let (($x130 (= arg0 (_ bv3 32))))
 (let ((?x107 (ite $x130 (_ bv0 2) (ite (and (not (= arg0 (_ bv0 32))) (not $x130)) (_ bv0 2) (_ bv3 2)))))
 (let (($x144 (= arg0 (_ bv0 32))))
 (let ((?x632 (ite $x144 (_ bv0 2) ?x107)))
 (= src.class ?x632))))))
(assert
 (let (($x130 (= arg0 (_ bv3 32))))
 (let ((?x185 (ite $x130 (_ bv0 1) (ite (and (not (= arg0 (_ bv0 32))) (not $x130)) (_ bv1 1) (_ bv0 1)))))
 (let (($x144 (= arg0 (_ bv0 32))))
 (let ((?x446 (ite $x144 (_ bv0 1) ?x185)))
 (= src.value ?x446))))))
(assert
 (= src.invalid (or (= src.class (_ bv3 2)))))
(assert
 (let (($x130 (= arg0 (_ bv3 32))))
 (let ((?x107 (ite $x130 (_ bv0 2) (ite (and (not (= arg0 (_ bv0 32))) (not $x130)) (_ bv0 2) (_ bv3 2)))))
 (let (($x144 (= arg0 (_ bv0 32))))
 (let ((?x632 (ite $x144 (_ bv0 2) ?x107)))
 (= dst.class ?x632))))))
(assert
 (let (($x130 (= arg0 (_ bv3 32))))
 (let ((?x185 (ite $x130 (_ bv0 1) (ite (and (not (= arg0 (_ bv0 32))) (not $x130)) (_ bv1 1) (_ bv0 1)))))
 (let (($x144 (= arg0 (_ bv0 32))))
 (let ((?x446 (ite $x144 (_ bv0 1) ?x185)))
 (= dst.value ?x446))))))
(assert
 (let (($x144 (= arg0 (_ bv0 32))))
 (let (($x20 (and $x144 false)))
 (let (($x130 (= arg0 (_ bv3 32))))
 (let (($x116 (and $x130 false)))
 (let (($x74 (not $x130)))
 (let (($x136 (not $x144)))
 (let (($x95 (and $x136 $x74)))
 (let (($x105 (and $x95 false)))
 (let (($x449 (= dst.class (_ bv3 2))))
 (let (($x393 (or $x449 $x105 $x105 $x105 $x105 $x116 $x116 $x116 $x116 $x20 $x20 $x20 $x20)))
 (= dst.invalid $x393))))))))))))
(assert
 (let (($x622 (= dst.class (_ bv0 2))))
(let (($x836 (= src.class (_ bv0 2))))
(or src.invalid dst.invalid (and (distinct src.class dst.class) true) (and $x836 $x622 (and (distinct src.value dst.value) true))))))
(check-sat)
