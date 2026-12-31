; benchmark generated from python API
(set-info :status unknown)
(declare-fun arg1 () (_ BitVec 16))
(declare-fun arg0 () (_ BitVec 16))
(assert
 true)
(assert
 (let ((?x81 (bvor (bvnot (bvor (bvnot arg0) (bvnot arg1))) (concat (_ bv0 8) (bvxor ((_ extract 7 0) arg0) ((_ extract 7 0) arg1))))))
(let ((?x14 (ite true ?x81 (_ bv0 16))))
(let (($x42 (not false)))
(let (($x33 (or false (and (distinct false false) true) (and $x42 $x42 (and (distinct ?x14 ?x14) true)))))
(let (($x58 (not true)))
(let (($x83 (or $x58 $x58)))
(or $x83 false $x33))))))))
(check-sat)
