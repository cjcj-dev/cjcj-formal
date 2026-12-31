; benchmark generated from python API
(set-info :status unknown)
(declare-fun arg0 () (_ BitVec 64))
(assert
 true)
(assert
 (let ((?x8 (bvsdiv_i arg0 (_ bv18446744073709551615 64))))
(let (($x41 (= arg0 (_ bv9223372036854775808 64))))
(let (($x7 (not $x41)))
(let ((?x21 (ite $x7 ?x8 (_ bv0 64))))
(let (($x14 (or false (and (distinct $x41 $x41) true) (and $x7 $x7 (and (distinct ?x21 ?x21) true)))))
(let (($x11 (not true)))
(let (($x37 (or $x11 $x11)))
(or $x37 false $x14)))))))))
(check-sat)
