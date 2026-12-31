; benchmark generated from python API
(set-info :status unknown)
(declare-fun arg0_start () (_ BitVec 64))
(declare-fun arg0_length () (_ BitVec 64))
(declare-fun arg1 () (_ BitVec 64))
(declare-fun arg0_data () (Array (_ BitVec 64) (_ BitVec 64)))
(assert
 (let (($x459 (bvsle (_ bv0 64) arg0_length)))
 (let (($x2278 (bvsle (_ bv0 64) arg0_start)))
 (and $x2278 $x459 (bvsle (_ bv0 64) (bvadd arg0_length arg0_start))))))
(assert
 (let ((?x9889 (select arg0_data (bvadd arg0_start arg1))))
(let (($x5465 (bvule arg0_length arg1)))
(let (($x10 (not $x5465)))
(let ((?x9868 (ite $x10 ?x9889 (_ bv0 64))))
(or $x5465 (and (distinct $x5465 $x5465) true) (and $x10 $x10 (and (distinct ?x9868 ?x9868) true))))))))
(check-sat)
(get-model)
