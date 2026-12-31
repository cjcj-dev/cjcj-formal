; benchmark generated from python API
(set-info :status unknown)
(assert
 true)
(assert
 (let (($x6 (not false)))
(let (($x28 (and $x6 $x6 (and (distinct (ite true (_ bv0 64) (_ bv0 64)) (ite true (_ bv0 64) (_ bv0 64))) true))))
(let (($x48 (or false (and (distinct false false) true) $x28)))
(let (($x11 (not true)))
(let (($x37 (or $x11 $x11)))
(or $x37 false $x48)))))))
(check-sat)
