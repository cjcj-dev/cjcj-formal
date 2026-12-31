; benchmark generated from python API
(set-info :status unknown)
(declare-fun arg0 () (_ BitVec 32))
(declare-fun arg1 () (_ BitVec 32))
(assert
 true)
(assert
 (let (($x21 (bvsle arg1 arg0)))
(let (($x5 (and (distinct $x21 $x21) true)))
(let (($x20 (not $x21)))
(let (($x264 (and (distinct $x20 $x20) true)))
(let ((?x29 (ite $x21 arg1 (_ bv0 32))))
(let ((?x26 (ite $x20 arg0 ?x29)))
(let (($x110 (not false)))
(let (($x41 (or false (and (distinct false false) true) (and $x110 $x110 (and (distinct ?x26 ?x26) true)))))
(let (($x74 (not true)))
(let (($x49 (or $x74 $x74)))
(or $x49 false $x41 $x264 $x5 $x264 $x5))))))))))))
(check-sat)
