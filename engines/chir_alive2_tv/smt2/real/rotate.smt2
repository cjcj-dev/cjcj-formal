; benchmark generated from python API
(set-info :status unknown)
(declare-fun arg0 () (_ BitVec 32))
(assert
 true)
(assert
 (let ((?x11 (concat ((_ extract 24 0) arg0) ((_ extract 31 25) arg0))))
(let ((?x81 (ite true ?x11 (_ bv0 32))))
(let (($x75 (not false)))
(let (($x6 (or false (and (distinct false false) true) (and $x75 $x75 (and (distinct ?x81 ?x81) true)))))
(let (($x58 (not true)))
(let (($x83 (or $x58 $x58)))
(or $x83 false $x6))))))))
(check-sat)
