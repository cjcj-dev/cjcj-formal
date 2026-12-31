; benchmark generated from python API
(set-info :status unknown)
(declare-fun arg1 () (_ BitVec 8))
(declare-fun arg0 () (_ BitVec 8))
(assert
 true)
(assert
 (let ((?x1039 (bvshl arg0 (concat (_ bv0 5) ((_ extract 2 0) arg1)))))
(let ((?x8554 (ite true ?x1039 (_ bv0 8))))
(let ((?x8479 (bvshl arg0 arg1)))
(let (($x9815 (bvule (_ bv8 4) ((_ extract 3 0) arg1))))
(let (($x513 (not (= ((_ extract 7 4) arg1) (_ bv0 4)))))
(let (($x9921 (or $x513 $x9815)))
(let (($x5441 (not $x9921)))
(let ((?x39 (ite $x5441 ?x8479 (_ bv0 8))))
(or false (and (distinct $x9921 false) true) (and $x5441 (not false) (and (distinct ?x39 ?x8554) true))))))))))))
(check-sat)
(get-model)
