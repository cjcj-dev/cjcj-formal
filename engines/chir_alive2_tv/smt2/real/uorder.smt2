; benchmark generated from python API
(set-info :status unknown)
(declare-fun arg1 () (_ BitVec 64))
(declare-fun arg0 () (_ BitVec 64))
(assert
 true)
(assert
 (let (($x23 (bvule arg0 arg1)))
(let (($x5 (and (distinct $x23 $x23) true)))
(let (($x33 (not $x23)))
(let (($x488 (and (distinct $x33 $x33) true)))
(let ((?x14 (ite $x23 arg1 (_ bv0 64))))
(let ((?x39 (ite $x33 arg0 ?x14)))
(let (($x7 (not false)))
(let (($x118 (or false (and (distinct false false) true) (and $x7 $x7 (and (distinct ?x39 ?x39) true)))))
(let (($x74 (not true)))
(let (($x49 (or $x74 $x74)))
(or $x49 false $x118 $x488 $x5 $x488 $x5))))))))))))
(check-sat)
