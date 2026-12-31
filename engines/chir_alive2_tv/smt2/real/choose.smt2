; benchmark generated from python API
(set-info :status unknown)
(declare-fun arg0_none () Bool)
(declare-fun arg0_value () (_ BitVec 64))
(assert
 true)
(assert
 (let (($x620 (and (distinct arg0_none arg0_none) true)))
(let (($x30 (not arg0_none)))
(let (($x774 (and (distinct $x30 $x30) true)))
(let ((?x18 (ite $x30 arg0_value (ite arg0_none (_ bv0 64) (_ bv0 64)))))
(let (($x10008 (not false)))
(let (($x543 (or false (and (distinct false false) true) (and $x10008 $x10008 (and (distinct ?x18 ?x18) true)))))
(let (($x6542 (not true)))
(let (($x10007 (or $x6542 $x6542)))
(or $x10007 false $x543 $x774 $x620 $x620 false $x774 $x620 $x620 false))))))))))
(check-sat)
