; benchmark generated from python API
(set-info :status unknown)
(declare-fun arg1 () (_ BitVec 64))
(declare-fun arg0 () (_ BitVec 32))
(assert
 true)
(assert
 (let ((?x64 (bvlshr arg0 (concat (_ bv0 27) ((_ extract 4 0) arg1)))))
(let ((?x52 (ite true ?x64 (_ bv0 32))))
(let (($x95 (not false)))
(let (($x35 (or false (and (distinct false false) true) (and $x95 $x95 (and (distinct ?x52 ?x52) true)))))
(let (($x58 (not true)))
(let (($x83 (or $x58 $x58)))
(or $x83 false $x35))))))))
(check-sat)
