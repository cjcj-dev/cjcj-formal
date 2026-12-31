; benchmark generated from python API
(set-info :status unknown)
(declare-fun arg0_start () (_ BitVec 64))
(declare-fun arg0_length () (_ BitVec 64))
(assert
 (let (($x264 (bvsle (_ bv0 64) (bvadd arg0_length arg0_start))))
 (let (($x20 (bvsle (_ bv0 64) arg0_length)))
 (let (($x71 (bvsle (_ bv0 64) arg0_start)))
 (and $x71 $x20 $x264)))))
(assert
 (let ((?x919 (ite true arg0_length (_ bv0 64))))
(let (($x118 (not false)))
(let (($x33 (or false (and (distinct false false) true) (and $x118 $x118 (and (distinct ?x919 ?x919) true)))))
(let (($x41 (not true)))
(let (($x114 (or $x41 $x41)))
(or $x114 false $x33)))))))
(check-sat)
