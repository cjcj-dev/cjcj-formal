; benchmark generated from python API
(set-info :status unknown)
(declare-fun arg0 () (_ BitVec 8))
(assert
 true)
(assert
 (let ((?x11 (bvadd (_ bv1 8) arg0)))
(let ((?x44 (ite true ?x11 (_ bv0 8))))
(let (($x21 (not false)))
(let (($x51 (or false (and (distinct false false) true) (and $x21 $x21 (and (distinct ?x44 ?x44) true)))))
(let (($x7 (not true)))
(let (($x23 (or $x7 $x7)))
(or $x23 false $x51))))))))
(check-sat)
