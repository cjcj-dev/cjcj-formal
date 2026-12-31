; benchmark generated from python API
(set-info :status unknown)
(declare-fun arg1 () (_ BitVec 32))
(declare-fun arg0 () (_ BitVec 32))
(assert
 true)
(assert
 (let ((?x37 (bvudiv_i arg0 arg1)))
(let (($x16 (= arg1 (_ bv0 32))))
(let (($x14 (not $x16)))
(let ((?x51 (ite $x14 ?x37 (_ bv0 32))))
(let (($x61 (or false (and (distinct $x16 $x16) true) (and $x14 $x14 (and (distinct ?x51 ?x51) true)))))
(let (($x28 (not true)))
(let (($x54 (or $x28 $x28)))
(or $x54 false $x61)))))))))
(check-sat)
