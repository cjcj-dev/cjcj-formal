; benchmark generated from python API
(set-info :status unknown)
(declare-fun arg0 () (_ BitVec 32))
(assert
 true)
(assert
 (let ((?x5 (bvadd (_ bv1 32) (bvmul (_ bv31 32) arg0))))
(let ((?x56 (ite true ?x5 (_ bv0 32))))
(let (($x75 (not false)))
(let (($x59 (or false (and (distinct false false) true) (and $x75 $x75 (and (distinct ?x56 ?x56) true)))))
(let (($x7 (not true)))
(let (($x23 (or $x7 $x7)))
(or $x23 false $x59))))))))
(check-sat)
