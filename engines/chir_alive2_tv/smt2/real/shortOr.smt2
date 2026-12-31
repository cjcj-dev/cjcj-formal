; benchmark generated from python API
(set-info :status unknown)
(declare-fun arg1 () (_ BitVec 16))
(declare-fun arg0 () (_ BitVec 16))
(assert
 true)
(assert
 (let (($x39 (= arg1 (_ bv0 16))))
(let (($x17 (not $x39)))
(let (($x49 (and (distinct $x17 $x17) true)))
(let (($x34 (and (distinct $x39 $x39) true)))
(let (($x10 (ite $x39 true (ite $x17 (= (bvurem_i arg0 arg1) (_ bv0 16)) false))))
(let (($x9 (not false)))
(let (($x71 (or false (and (distinct false false) true) (and $x9 $x9 (and (distinct $x10 $x10) true)))))
(let (($x25 (not true)))
(let (($x48 (or $x25 $x25)))
(or $x48 false $x71 $x34 $x49 $x34 $x49)))))))))))
(check-sat)
