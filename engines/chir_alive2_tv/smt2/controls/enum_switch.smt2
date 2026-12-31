; benchmark generated from python API
(set-info :status unknown)
(declare-fun arg0_tag () (_ BitVec 32))
(assert
 (not (or (not (= ((_ extract 31 2) arg0_tag) (_ bv0 30))) (= ((_ extract 1 0) arg0_tag) (_ bv3 2)))))
(assert
 (let (($x47 (= arg0_tag (_ bv0 32))))
(let ((?x6097 (ite $x47 (_ bv0 64) (ite (= arg0_tag (_ bv1 32)) (_ bv18446744073709551615 64) (ite (= arg0_tag (_ bv2 32)) (_ bv1 64) (_ bv0 64))))))
(let (($x3265 (= arg0_tag (_ bv2 32))))
(let (($x9815 (= arg0_tag (_ bv1 32))))
(let (($x39 (not $x9815)))
(let (($x71 (not $x47)))
(let (($x513 (and $x71 $x39 $x3265)))
(let (($x1078 (and $x71 $x9815)))
(let ((?x413 (ite $x47 (_ bv18446744073709551615 64) (ite $x1078 (_ bv0 64) (ite $x513 (_ bv1 64) (_ bv0 64))))))
(let (($x1344 (not false)))
(or false (and (distinct false false) true) (and $x1344 $x1344 (and (distinct ?x413 ?x6097) true))))))))))))))
(check-sat)
(get-model)
