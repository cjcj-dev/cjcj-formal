; benchmark generated from python API
(set-info :status unknown)
(declare-fun arg0 () (_ BitVec 8))
(assert
 true)
(assert
 (let ((?x18 (bvadd (_ bv511 9) (concat ((_ extract 7 7) (bvadd (_ bv1 8) arg0)) (bvadd (_ bv1 8) arg0)))))
(let (($x110 (= (concat ((_ extract 7 7) arg0) arg0) ?x18)))
(let ((?x35 (ite $x110 arg0 (_ bv0 8))))
(let (($x67 (not $x110)))
(let (($x44 (not $x67)))
(let (($x46 (or false (and (distinct $x67 $x67) true) (and $x44 $x44 (and (distinct ?x35 ?x35) true)))))
(let (($x41 (not true)))
(let (($x51 (or $x41 $x41)))
(or $x51 false $x46))))))))))
(check-sat)
