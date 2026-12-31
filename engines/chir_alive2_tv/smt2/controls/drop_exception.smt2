; benchmark generated from python API
(set-info :status unknown)
(declare-fun arg0 () (_ BitVec 8))
(assert
 true)
(assert
 (let ((?x9872 (ite true arg0 (_ bv0 8))))
(let ((?x9815 (bvadd (_ bv511 9) (concat ((_ extract 7 7) (bvadd (_ bv1 8) arg0)) (bvadd (_ bv1 8) arg0)))))
(let (($x1039 (= (concat ((_ extract 7 7) arg0) arg0) ?x9815)))
(let ((?x3879 (ite $x1039 arg0 (_ bv0 8))))
(or false (and (distinct (not $x1039) false) true) (and (not (not $x1039)) (not false) (and (distinct ?x3879 ?x9872) true))))))))
(check-sat)
(get-model)
