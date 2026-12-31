; benchmark generated from python API
(set-info :status unknown)
(declare-fun arg1 () (_ BitVec 16))
(declare-fun arg0 () (_ BitVec 16))
(assert
 true)
(assert
 (let ((?x39 (bvsdiv_i arg0 arg1)))
(let (($x5441 (and (= arg0 (_ bv32768 16)) (= arg1 (_ bv65535 16)))))
(let (($x51 (= arg1 (_ bv0 16))))
(let (($x8479 (or $x51 $x5441)))
(let (($x6408 (not $x8479)))
(let ((?x3879 (ite $x6408 ?x39 (_ bv0 16))))
(let ((?x2278 (bvsrem_i arg0 arg1)))
(let (($x5208 (not $x51)))
(let ((?x9815 (ite $x5208 ?x2278 (_ bv0 16))))
(or false (and (distinct $x51 $x8479) true) (and $x5208 $x6408 (and (distinct ?x9815 ?x3879) true)))))))))))))
(check-sat)
(get-model)
