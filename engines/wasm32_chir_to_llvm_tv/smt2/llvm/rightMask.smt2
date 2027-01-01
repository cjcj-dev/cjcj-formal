; Wasm translation wasm32-js llvm @_CN6corpus9rightMaskHms rightMask
; class 0 return, 1 arithmetic, 2 overflow, 3 incomplete
(set-logic QF_UFBV)
; benchmark generated from python API
(set-info :status unknown)
(declare-fun arg1 () (_ BitVec 16))
(declare-fun src.class () (_ BitVec 2))
(declare-fun arg0 () (_ BitVec 64))
(declare-fun src.value () (_ BitVec 64))
(declare-fun src.invalid () Bool)
(declare-fun dst.class () (_ BitVec 2))
(declare-fun dst.value () (_ BitVec 64))
(declare-fun dst.invalid () Bool)
(assert
 (let (($x533 (and true (not (bvuge arg1 (_ bv64 16))))))
 (let ((?x470 (ite $x533 (_ bv0 2) (ite (and true (bvuge arg1 (_ bv64 16))) (_ bv1 2) (_ bv3 2)))))
 (= src.class ?x470))))
(assert
 (let ((?x692 (bvand (bvlshr arg0 ((_ zero_extend 48) arg1)) (_ bv65535 64))))
 (let (($x533 (and true (not (bvuge arg1 (_ bv64 16))))))
 (let ((?x398 (ite $x533 ?x692 (_ bv0 64))))
 (= src.value ?x398)))))
(assert
 (= src.invalid (or (= src.class (_ bv3 2)))))
(assert
 (let (($x689 (or (not (= ((_ extract 15 7) arg1) (_ bv0 9))) (bvule (_ bv64 7) ((_ extract 6 0) arg1)))))
 (let (($x1714 (not $x689)))
 (let (($x489 (bvsle (_ bv0 16) arg1)))
 (let (($x413 (and $x689 $x489)))
 (let (($x472 (and $x689 (not $x489))))
 (let ((?x605 (ite $x472 (_ bv1 2) (ite $x413 (_ bv1 2) (ite $x1714 (_ bv0 2) (_ bv3 2))))))
 (= dst.class ?x605))))))))
(assert
 (let ((?x692 (bvand (bvlshr arg0 ((_ zero_extend 48) arg1)) (_ bv65535 64))))
 (let (($x689 (or (not (= ((_ extract 15 7) arg1) (_ bv0 9))) (bvule (_ bv64 7) ((_ extract 6 0) arg1)))))
 (let (($x1714 (not $x689)))
 (let ((?x495 (ite $x1714 ?x692 (_ bv0 64))))
 (= dst.value ?x495))))))
(assert
 (let (($x689 (or (not (= ((_ extract 15 7) arg1) (_ bv0 9))) (bvule (_ bv64 7) ((_ extract 6 0) arg1)))))
 (let (($x1714 (not $x689)))
 (let (($x577 (and $x1714 false)))
 (let (($x434 (and $x1714 (bvuge ((_ zero_extend 48) arg1) (_ bv64 64)))))
 (let (($x488 (= dst.class (_ bv3 2))))
 (= dst.invalid (or $x488 $x434 $x577 $x577 $x577 $x577))))))))
(assert
 (let (($x494 (= dst.class (_ bv0 2))))
(let (($x493 (= src.class (_ bv0 2))))
(or src.invalid dst.invalid (and (distinct src.class dst.class) true) (and $x493 $x494 (and (distinct src.value dst.value) true))))))
(check-sat)
