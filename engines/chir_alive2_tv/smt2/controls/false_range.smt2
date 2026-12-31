; benchmark generated from python API
(set-info :status unknown)
(declare-fun arg0 () (_ BitVec 64))
(assert
 true)
(assert
 (let ((?x9921 (bvadd (_ bv1 64) arg0)))
(let ((?x459 (ite true ?x9921 (_ bv0 64))))
(let (($x9869 (= (concat ((_ extract 63 63) arg0) arg0) (bvadd (_ bv36893488147419103231 65) (concat ((_ extract 63 63) ?x9921) ?x9921)))))
(let ((?x5208 (ite $x9869 ?x9921 (_ bv0 64))))
(or false (and (distinct (not $x9869) false) true) (and (not (not $x9869)) (not false) (and (distinct ?x5208 ?x459) true))))))))
(check-sat)
(get-model)
