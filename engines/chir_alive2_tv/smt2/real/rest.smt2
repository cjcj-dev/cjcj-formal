; benchmark generated from python API
(set-info :status unknown)
(declare-fun arg1 () (_ BitVec 16))
(declare-fun arg0 () (_ BitVec 16))
(assert
 true)
(assert
 (let ((?x61 (bvsrem_i arg0 arg1)))
(let (($x59 (= arg1 (_ bv0 16))))
(let (($x6 (not $x59)))
(let ((?x14 (ite $x6 ?x61 (_ bv0 16))))
(let (($x48 (or false (and (distinct $x59 $x59) true) (and $x6 $x6 (and (distinct ?x14 ?x14) true)))))
(let (($x11 (not true)))
(let (($x37 (or $x11 $x11)))
(or $x37 false $x48)))))))))
(check-sat)
