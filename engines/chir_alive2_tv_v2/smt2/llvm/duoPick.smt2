; CHIR translation llvm @_CN6corpus7duoPickHRNY_3DuoIiEb duoPick
; class 0 return, 1 arithmetic, 2 overflow, 3 incomplete
(set-logic QF_BV)
; benchmark generated from python API
(set-info :status unknown)
(declare-fun arg0.base () (_ BitVec 64))
(declare-fun arg1 () (_ BitVec 1))
(declare-fun src.class () (_ BitVec 2))
(declare-fun arg0.image () (_ BitVec 64))
(declare-fun src.value () (_ BitVec 32))
(declare-fun src.invalid () Bool)
(declare-fun dst.class () (_ BitVec 2))
(declare-fun dst.value () (_ BitVec 32))
(declare-fun dst.invalid () Bool)
(assert
 (and (distinct arg0.base (_ bv0 64)) true))
(assert
 (= (bvand arg0.base (_ bv3 64)) (_ bv0 64)))
(assert
 (bvule arg0.base (_ bv18446744073709551607 64)))
(assert
 (let (($x634 (= arg1 (_ bv1 1))))
 (let ((?x10 (ite $x634 (_ bv0 2) (ite (not $x634) (_ bv0 2) (_ bv3 2)))))
 (= src.class ?x10))))
(assert
 (let ((?x340 ((_ extract 31 0) arg0.image)))
 (let ((?x522 ((_ extract 63 32) arg0.image)))
 (let ((?x586 (bvadd ?x522 ?x340)))
 (let (($x634 (= arg1 (_ bv1 1))))
 (let (($x390 (not $x634)))
 (let ((?x768 (bvadd ?x340 ?x340)))
 (let ((?x302 (ite $x634 ?x768 (ite $x390 ?x586 (_ bv0 32)))))
 (= src.value ?x302)))))))))
(assert
 (= src.invalid (or (= src.class (_ bv3 2)))))
(assert
 (let (($x634 (= arg1 (_ bv1 1))))
 (let ((?x10 (ite $x634 (_ bv0 2) (ite (not $x634) (_ bv0 2) (_ bv3 2)))))
 (= dst.class ?x10))))
(assert
 (let ((?x340 ((_ extract 31 0) arg0.image)))
 (let ((?x522 ((_ extract 63 32) arg0.image)))
 (let ((?x586 (bvadd ?x522 ?x340)))
 (let (($x634 (= arg1 (_ bv1 1))))
 (let (($x390 (not $x634)))
 (let ((?x768 (bvadd ?x340 ?x340)))
 (let ((?x302 (ite $x634 ?x768 (ite $x390 ?x586 (_ bv0 32)))))
 (= dst.value ?x302)))))))))
(assert
 (let (($x634 (= arg1 (_ bv1 1))))
 (let (($x524 (and $x634 false)))
 (let (($x680 (and (distinct (bvand (bvadd arg0.base (_ bv0 64)) (_ bv0 64)) (_ bv0 64)) true)))
 (let (($x80 (and $x634 $x680)))
 (let (($x390 (not $x634)))
 (let (($x474 (and $x390 false)))
 (let (($x686 (and $x390 $x680)))
 (let (($x14 (and $x390 (and (distinct (bvand (bvadd arg0.base (_ bv4 64)) (_ bv0 64)) (_ bv0 64)) true))))
 (let (($x447 (= dst.class (_ bv3 2))))
 (let (($x383 (or $x447 $x474 $x14 $x474 $x474 $x474 $x686 $x474 $x474 $x524 $x80 $x524 $x524 $x524 $x80 $x524 $x524)))
 (= dst.invalid $x383))))))))))))
(assert
 (let (($x313 (= dst.class (_ bv0 2))))
(let (($x578 (= src.class (_ bv0 2))))
(or src.invalid dst.invalid (and (distinct src.class dst.class) true) (and $x578 $x313 (and (distinct src.value dst.value) true))))))
(check-sat)
