; benchmark generated from python API
(set-info :status unknown)
(declare-fun arg0 () (_ BitVec 64))
(assert
 true)
(assert
 (let (($x28 (and (distinct true true) true)))
(let (($x84 (not false)))
(let (($x33 (and $x84 $x84 (and (distinct (ite true arg0 (_ bv0 64)) (ite true arg0 (_ bv0 64))) true))))
(let (($x456 (or false (and (distinct false false) true) $x33)))
(let (($x41 (not true)))
(let (($x51 (or $x41 $x41)))
(or $x51 false $x456 false $x28))))))))
(check-sat)
