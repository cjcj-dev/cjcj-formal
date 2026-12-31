; benchmark generated from python API
(set-info :status unknown)
(declare-fun arg0 () (_ BitVec 64))
(assert
 true)
(assert
 (let (($x51 (not false)))
(let (($x31 (and $x51 $x51 (and (distinct (ite true arg0 (_ bv0 64)) (ite true arg0 (_ bv0 64))) true))))
(let (($x17 (or false (and (distinct false false) true) $x31)))
(let (($x58 (not true)))
(let (($x83 (or $x58 $x58)))
(or $x83 false $x17)))))))
(check-sat)
