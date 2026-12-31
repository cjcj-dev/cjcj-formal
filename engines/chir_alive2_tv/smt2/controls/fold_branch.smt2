; benchmark generated from python API
(set-info :status unknown)
(declare-fun arg0 () (_ BitVec 64))
(assert
 true)
(assert
 (let ((?x456 (ite true (_ bv18446744073709551611 64) (_ bv0 64))))
(let (($x5208 (bvsle (_ bv18446744073709551611 64) arg0)))
(let (($x377 (and $x5208 (not (bvsle arg0 (_ bv19 64))))))
(let ((?x716 (ite $x377 (_ bv19 64) (ite (and $x5208 (bvsle arg0 (_ bv19 64))) arg0 (_ bv0 64)))))
(let (($x459 (not $x5208)))
(let ((?x1078 (ite $x459 (_ bv18446744073709551611 64) ?x716)))
(let (($x5441 (not false)))
(or false (and (distinct false false) true) (and $x5441 $x5441 (and (distinct ?x1078 ?x456) true)))))))))))
(check-sat)
(get-model)
