; CHIR translation chir @_CN6corpus6duoMinHRNY_3DuoIiE inline_min
; class 0 return, 1 arithmetic, 2 overflow, 3 incomplete
(set-logic QF_BV)
; benchmark generated from python API
(set-info :status unknown)
(declare-fun arg0.base () (_ BitVec 64))
(declare-fun arg0.image () (_ BitVec 64))
(declare-fun src.class () (_ BitVec 2))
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
 (let ((?x340 ((_ extract 31 0) arg0.image)))
 (let ((?x522 ((_ extract 63 32) arg0.image)))
 (let (($x388 (bvsle ?x522 ?x340)))
 (let (($x336 (not $x388)))
 (let ((?x417 (ite $x388 (_ bv0 2) (ite $x336 (_ bv0 2) (_ bv3 2)))))
 (= src.class ?x417)))))))
(assert
 (let ((?x340 ((_ extract 31 0) arg0.image)))
 (let ((?x522 ((_ extract 63 32) arg0.image)))
 (let (($x388 (bvsle ?x522 ?x340)))
 (let (($x336 (not $x388)))
 (let ((?x503 (ite $x388 ?x522 (ite $x336 ?x340 (_ bv0 32)))))
 (= src.value ?x503)))))))
(assert
 (= src.invalid (or (= src.class (_ bv3 2)))))
(assert
 (let ((?x522 ((_ extract 63 32) arg0.image)))
 (let ((?x340 ((_ extract 31 0) arg0.image)))
 (let (($x389 (bvsle ?x340 ?x522)))
 (let ((?x374 (ite $x389 (_ bv0 2) (_ bv3 2))))
 (let (($x637 (not $x389)))
 (let ((?x663 (ite $x637 (_ bv0 2) ?x374)))
 (= dst.class ?x663))))))))
(assert
 (let ((?x522 ((_ extract 63 32) arg0.image)))
 (let ((?x340 ((_ extract 31 0) arg0.image)))
 (let (($x389 (bvsle ?x340 ?x522)))
 (let ((?x586 (ite $x389 ?x522 (_ bv0 32))))
 (let (($x637 (not $x389)))
 (let ((?x520 (ite $x637 ?x340 ?x586)))
 (= dst.value ?x520))))))))
(assert
 (= dst.invalid (or (= dst.class (_ bv3 2)))))
(assert
 (let (($x71 (= dst.class (_ bv0 2))))
 (let (($x59 (= src.class (_ bv0 2))))
 (or src.invalid dst.invalid (and (distinct src.class dst.class) true) (and $x59 $x71 (and (distinct src.value dst.value) true))))))
(assert
 (not src.invalid))
(assert
 (and (distinct dst.class (_ bv3 2)) true))
(check-sat)
(get-model)
