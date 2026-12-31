; benchmark generated from python API
(set-info :status unknown)
(declare-fun arg0 () (_ BitVec 32))
(assert
 true)
(assert
 (let ((?x28 (bvadd (_ bv2 32) arg0)))
(let (($x9 (= (concat ((_ extract 31 31) arg0) arg0) (bvadd (_ bv8589934590 33) (concat ((_ extract 31 31) ?x28) ?x28)))))
(let ((?x338 (ite $x9 ?x28 (_ bv0 32))))
(let (($x75 (not $x9)))
(let (($x60 (not $x75)))
(let (($x74 (or false (and (distinct $x75 $x75) true) (and $x60 $x60 (and (distinct ?x338 ?x338) true)))))
(let (($x41 (not true)))
(let (($x51 (or $x41 $x41)))
(or $x51 false $x74))))))))))
(check-sat)
