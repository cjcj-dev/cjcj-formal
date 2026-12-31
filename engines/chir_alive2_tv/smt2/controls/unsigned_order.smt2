; benchmark generated from python API
(set-info :status unknown)
(declare-fun arg1 () (_ BitVec 32))
(declare-fun arg0 () (_ BitVec 32))
(assert
 true)
(assert
 (let (($x9773 (bvule arg1 arg0)))
(let ((?x1344 (ite $x9773 arg1 (_ bv0 32))))
(let (($x716 (not $x9773)))
(let ((?x9879 (ite $x716 arg0 ?x1344)))
(let (($x459 (bvsle arg1 arg0)))
(let ((?x3879 (ite $x459 arg1 (_ bv0 32))))
(let (($x6495 (not $x459)))
(let ((?x9872 (ite $x6495 arg0 ?x3879)))
(let (($x10 (not false)))
(or false (and (distinct false false) true) (and $x10 $x10 (and (distinct ?x9872 ?x9879) true)))))))))))))
(check-sat)
(get-model)
