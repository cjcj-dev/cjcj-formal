; benchmark generated from python API
(set-info :status unknown)
(declare-fun arg0 () (_ BitVec 32))
(assert
 true)
(assert
 (let ((?x44 (bvadd (_ bv4294967295 32) arg0)))
(let (($x50 (= (concat ((_ extract 31 31) arg0) arg0) (bvadd (_ bv1 33) (concat ((_ extract 31 31) ?x44) ?x44)))))
(let ((?x21 (ite $x50 ?x44 (_ bv0 32))))
(let (($x51 (not $x50)))
(let (($x31 (not $x51)))
(let (($x28 (or false (and (distinct $x51 $x51) true) (and $x31 $x31 (and (distinct ?x21 ?x21) true)))))
(let (($x7 (not true)))
(let (($x11 (or $x7 $x7)))
(or $x11 false $x28))))))))))
(check-sat)
