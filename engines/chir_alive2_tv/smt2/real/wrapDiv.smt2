; benchmark generated from python API
(set-info :status unknown)
(declare-fun arg1 () (_ BitVec 8))
(declare-fun arg0 () (_ BitVec 8))
(assert
 true)
(assert
 (let ((?x10 (bvsdiv_i arg0 arg1)))
(let (($x44 (= arg1 (_ bv0 8))))
(let (($x49 (not $x44)))
(let ((?x26 (ite $x49 ?x10 (_ bv0 8))))
(let (($x74 (or false (and (distinct $x44 $x44) true) (and $x49 $x49 (and (distinct ?x26 ?x26) true)))))
(let (($x7 (not true)))
(let (($x23 (or $x7 $x7)))
(or $x23 false $x74)))))))))
(check-sat)
