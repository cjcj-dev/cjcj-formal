; benchmark generated from python API
(set-info :status unknown)
(declare-fun arg0 () (_ BitVec 32))
(assert
 true)
(assert
 (let ((?x55 (bvashr arg0 (_ bv31 32))))
(let ((?x76 (ite true ?x55 (_ bv0 32))))
(let (($x41 (not false)))
(let (($x17 (or false (and (distinct false false) true) (and $x41 $x41 (and (distinct ?x76 ?x76) true)))))
(let (($x58 (not true)))
(let (($x83 (or $x58 $x58)))
(or $x83 false $x17))))))))
(check-sat)
