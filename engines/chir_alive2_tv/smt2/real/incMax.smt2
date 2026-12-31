; benchmark generated from python API
(set-info :status unknown)
(declare-fun arg0 () (_ BitVec 64))
(assert
 true)
(assert
 (let ((?x17 (bvadd (_ bv1 64) arg0)))
(let (($x24 (= (concat ((_ extract 63 63) arg0) arg0) (bvadd (_ bv36893488147419103231 65) (concat ((_ extract 63 63) ?x17) ?x17)))))
(let ((?x9 (ite $x24 ?x17 (_ bv0 64))))
(let (($x25 (not $x24)))
(let (($x12 (not $x25)))
(let (($x37 (or false (and (distinct $x25 $x25) true) (and $x12 $x12 (and (distinct ?x9 ?x9) true)))))
(let (($x7 (not true)))
(let (($x11 (or $x7 $x7)))
(or $x11 false $x37))))))))))
(check-sat)
