; benchmark generated from python API
(set-info :status unknown)
(declare-fun arg0 () (_ BitVec 16))
(assert
 true)
(assert
 (let (($x52 (not false)))
(let (($x41 (and $x52 $x52 (and (distinct (ite true arg0 (_ bv0 16)) (ite true arg0 (_ bv0 16))) true))))
(let (($x74 (or false (and (distinct false false) true) $x41)))
(let (($x7 (not true)))
(let (($x23 (or $x7 $x7)))
(or $x23 false $x74)))))))
(check-sat)
