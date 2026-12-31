; benchmark generated from python API
(set-info :status unknown)
(declare-fun arg0_none () Bool)
(declare-fun arg0_value () (_ BitVec 64))
(assert
 true)
(assert
 (let ((?x71 (ite arg0_none (_ bv1 64) (_ bv0 64))))
(let (($x6408 (not arg0_none)))
(let ((?x1078 (ite $x6408 arg0_value ?x71)))
(let ((?x47 (ite $x6408 arg0_value (ite arg0_none (_ bv0 64) (_ bv0 64)))))
(let (($x3265 (not false)))
(or false (and (distinct false false) true) (and $x3265 $x3265 (and (distinct ?x47 ?x1078) true)))))))))
(check-sat)
(get-model)
