; benchmark generated from python API
(set-info :status unknown)
(declare-fun arg0 () (_ BitVec 64))
(assert
 true)
(assert
 (let ((?x9884 (bvsdiv_i arg0 (_ bv18446744073709551615 64))))
(let ((?x1344 (ite true ?x9884 (_ bv0 64))))
(let (($x3265 (= arg0 (_ bv9223372036854775808 64))))
(let (($x5495 (not $x3265)))
(let ((?x377 (ite $x5495 ?x9884 (_ bv0 64))))
(or false (and (distinct $x3265 false) true) (and $x5495 (not false) (and (distinct ?x377 ?x1344) true)))))))))
(check-sat)
(get-model)
