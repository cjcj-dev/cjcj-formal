; CHIR translation llvm @_CN6corpus10cellSelectHCNY_4CellIiEbi cellSelect
; class 0 return, 1 arithmetic, 2 overflow, 3 incomplete
(set-logic QF_BV)
; benchmark generated from python API
(set-info :status unknown)
(declare-fun arg0.base () (_ BitVec 64))
(declare-fun arg1 () (_ BitVec 1))
(declare-fun src.class () (_ BitVec 2))
(declare-fun arg2 () (_ BitVec 32))
(declare-fun arg0.image () (_ BitVec 96))
(declare-fun src.value () (_ BitVec 32))
(declare-fun src.invalid () Bool)
(declare-fun dst.class () (_ BitVec 2))
(declare-fun dst.value () (_ BitVec 32))
(declare-fun dst.invalid () Bool)
(assert
 (and (distinct arg0.base (_ bv0 64)) true))
(assert
 (= (bvand arg0.base (_ bv7 64)) (_ bv0 64)))
(assert
 (bvule arg0.base (_ bv18446744073709551603 64)))
(assert
 (let (($x470 (= arg1 (_ bv1 1))))
 (let ((?x283 (ite $x470 (_ bv0 2) (ite (not $x470) (_ bv0 2) (_ bv3 2)))))
 (= src.class ?x283))))
(assert
 (let ((?x636 ((_ extract 95 64) arg0.image)))
 (let (($x470 (= arg1 (_ bv1 1))))
 (let ((?x650 (ite $x470 ?x636 (ite (not $x470) arg2 (_ bv0 32)))))
 (= src.value ?x650)))))
(assert
 (= src.invalid (or (= src.class (_ bv3 2)))))
(assert
 (let (($x470 (= arg1 (_ bv1 1))))
 (let ((?x283 (ite $x470 (_ bv0 2) (ite (not $x470) (_ bv0 2) (_ bv3 2)))))
 (= dst.class ?x283))))
(assert
 (let ((?x636 ((_ extract 95 64) arg0.image)))
 (let (($x470 (= arg1 (_ bv1 1))))
 (let ((?x650 (ite $x470 ?x636 (ite (not $x470) arg2 (_ bv0 32)))))
 (= dst.value ?x650)))))
(assert
 (let (($x470 (= arg1 (_ bv1 1))))
 (let (($x633 (and $x470 false)))
 (let (($x637 (and $x470 (and (distinct (bvand (bvadd arg0.base (_ bv8 64)) (_ bv7 64)) (_ bv0 64)) true))))
 (let (($x290 (not $x470)))
 (let (($x627 (and $x290 false)))
 (let (($x421 (= dst.class (_ bv3 2))))
 (= dst.invalid (or $x421 $x627 $x627 $x627 $x627 $x633 $x633 $x637 $x633 $x633 $x633 $x633)))))))))
(assert
 (let (($x279 (= dst.class (_ bv0 2))))
(let (($x50 (= src.class (_ bv0 2))))
(or src.invalid dst.invalid (and (distinct src.class dst.class) true) (and $x50 $x279 (and (distinct src.value dst.value) true))))))
(check-sat)
