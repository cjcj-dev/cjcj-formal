; benchmark generated from python API
(set-info :status unknown)
(declare-fun arg0 () (_ BitVec 8))
(assert
 true)
(assert
 (let ((?x377 (bvadd (_ bv1 8) arg0)))
(let (($x5441 (= (concat (_ bv0 1) arg0) (bvadd (_ bv511 9) (concat (_ bv0 1) ?x377)))))
(let ((?x9921 (ite $x5441 ?x377 (_ bv0 8))))
(let ((?x513 (ite true ?x377 (_ bv0 8))))
(or false (and (distinct false (not $x5441)) true) (and (not false) (not (not $x5441)) (and (distinct ?x513 ?x9921) true))))))))
(check-sat)
(get-model)
