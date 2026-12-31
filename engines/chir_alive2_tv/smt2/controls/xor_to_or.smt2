; benchmark generated from python API
(set-info :status unknown)
(declare-fun arg1 () (_ BitVec 64))
(declare-fun arg0 () (_ BitVec 64))
(assert
 true)
(assert
 (let ((?x8479 (bvxor arg1 (bvor arg0 arg1))))
(let ((?x5495 (ite true ?x8479 (_ bv0 64))))
(let ((?x1344 (ite true arg0 (_ bv0 64))))
(let (($x9434 (not false)))
(or false (and (distinct false false) true) (and $x9434 $x9434 (and (distinct ?x1344 ?x5495) true))))))))
(check-sat)
(get-model)
