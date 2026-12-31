; benchmark generated from python API
(set-info :status unknown)
(declare-fun arg0 () (_ BitVec 16))
(assert
 true)
(assert
 (let (($x50 (not false)))
(let (($x456 (and $x50 $x50 (and (distinct (ite true arg0 (_ bv0 16)) (ite true arg0 (_ bv0 16))) true))))
(let (($x74 (or false (and (distinct false false) true) $x456)))
(let (($x41 (not true)))
(let (($x51 (or $x41 $x41)))
(or $x51 false $x74)))))))
(check-sat)
