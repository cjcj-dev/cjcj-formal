; benchmark generated from python API
(set-info :status unknown)
(declare-fun arg0 () (_ BitVec 8))
(assert
 true)
(assert
 (let ((?x58 (bvadd (_ bv255 8) arg0)))
(let (($x17 (= (concat (_ bv0 1) arg0) (bvadd (_ bv1 9) (concat (_ bv0 1) ?x58)))))
(let ((?x8 (ite $x17 ?x58 (_ bv0 8))))
(let (($x54 (not $x17)))
(let (($x69 (not $x54)))
(let (($x48 (or false (and (distinct $x54 $x54) true) (and $x69 $x69 (and (distinct ?x8 ?x8) true)))))
(let (($x18 (not true)))
(let (($x47 (or $x18 $x18)))
(or $x47 false $x48))))))))))
(check-sat)
