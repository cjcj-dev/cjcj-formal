; CHIR translation chir @_CN6corpus10cellSelectHCNY_4CellIiEbi cellSelect
; class 0 return, 1 arithmetic, 2 overflow, 3 incomplete
(set-logic QF_BV)
; benchmark generated from python API
(set-info :status unknown)
(declare-fun arg0.base () (_ BitVec 64))
(declare-fun arg1 () (_ BitVec 1))
(declare-fun src.class () (_ BitVec 2))
(declare-fun arg0.image () (_ BitVec 96))
(declare-fun arg2 () (_ BitVec 32))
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
 (let ((?x72 (ite $x470 (_ bv0 2) (_ bv3 2))))
 (let (($x290 (not $x470)))
 (let ((?x397 (ite $x290 (_ bv0 2) ?x72)))
 (= src.class ?x397))))))
(assert
 (let ((?x636 ((_ extract 95 64) arg0.image)))
 (let (($x470 (= arg1 (_ bv1 1))))
 (let ((?x13 (ite $x470 ?x636 (_ bv0 32))))
 (let (($x290 (not $x470)))
 (let ((?x388 (ite $x290 arg2 ?x13)))
 (= src.value ?x388)))))))
(assert
 (= src.invalid (or (= src.class (_ bv3 2)))))
(assert
 (let (($x470 (= arg1 (_ bv1 1))))
 (let ((?x649 (ite $x470 (_ bv0 2) (ite (not $x470) (_ bv0 2) (_ bv3 2)))))
 (= dst.class ?x649))))
(assert
 (let ((?x636 ((_ extract 95 64) arg0.image)))
 (let (($x470 (= arg1 (_ bv1 1))))
 (let ((?x471 (ite $x470 ?x636 (ite (not $x470) arg2 (_ bv0 32)))))
 (= dst.value ?x471)))))
(assert
 (= dst.invalid (or (= dst.class (_ bv3 2)))))
(assert
 (let (($x283 (= dst.class (_ bv0 2))))
(let (($x635 (= src.class (_ bv0 2))))
(or src.invalid dst.invalid (and (distinct src.class dst.class) true) (and $x635 $x283 (and (distinct src.value dst.value) true))))))
(check-sat)
