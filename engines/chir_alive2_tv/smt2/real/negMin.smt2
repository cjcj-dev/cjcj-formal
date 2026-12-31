; benchmark generated from python API
(set-info :status unknown)
(declare-fun arg0 () (_ BitVec 8))
(assert
 true)
(assert
 (let ((?x18 (bvmul (_ bv255 8) arg0)))
(let (($x8 (= (bvmul (_ bv511 9) (concat ((_ extract 7 7) arg0) arg0)) (concat ((_ extract 7 7) ?x18) ?x18))))
(let ((?x36 (ite $x8 ?x18 (_ bv0 8))))
(let (($x17 (not $x8)))
(let (($x37 (not $x17)))
(let (($x19 (or false (and (distinct $x17 $x17) true) (and $x37 $x37 (and (distinct ?x36 ?x36) true)))))
(let (($x7 (not true)))
(let (($x11 (or $x7 $x7)))
(or $x11 false $x19))))))))))
(check-sat)
