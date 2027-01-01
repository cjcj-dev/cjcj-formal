; CHIR translation chir @_CN6corpus9cellGuardHCNY_4CellIaEa cellGuard
; class 0 return, 1 arithmetic, 2 overflow, 3 incomplete
(set-logic QF_BV)
; benchmark generated from python API
(set-info :status unknown)
(declare-fun arg0.base () (_ BitVec 64))
(declare-fun arg1 () (_ BitVec 8))
(declare-fun src.class () (_ BitVec 2))
(declare-fun arg0.image () (_ BitVec 72))
(declare-fun src.value () (_ BitVec 8))
(declare-fun src.invalid () Bool)
(declare-fun dst.class () (_ BitVec 2))
(declare-fun dst.value () (_ BitVec 8))
(declare-fun dst.invalid () Bool)
(assert
 (and (distinct arg0.base (_ bv0 64)) true))
(assert
 (= (bvand arg0.base (_ bv7 64)) (_ bv0 64)))
(assert
 (bvule arg0.base (_ bv18446744073709551606 64)))
(assert
 (let (($x432 (= arg1 (_ bv0 8))))
 (let (($x372 (not $x432)))
 (let (($x35 (and true $x372)))
 (let ((?x51 (ite $x35 (_ bv0 2) (ite (and true $x432) (_ bv1 2) (_ bv3 2)))))
 (= src.class ?x51))))))
(assert
 (let ((?x410 ((_ extract 71 64) arg0.image)))
 (let ((?x379 (bvsdiv ?x410 arg1)))
 (let (($x432 (= arg1 (_ bv0 8))))
 (let (($x372 (not $x432)))
 (let (($x35 (and true $x372)))
 (let ((?x386 (ite $x35 ?x379 (_ bv0 8))))
 (= src.value ?x386))))))))
(assert
 (= src.invalid (or (= src.class (_ bv3 2)))))
(assert
 (let (($x432 (= arg1 (_ bv0 8))))
 (let (($x372 (not $x432)))
 (let (($x35 (and true $x372)))
 (let ((?x51 (ite $x35 (_ bv0 2) (ite (and true $x432) (_ bv1 2) (_ bv3 2)))))
 (= dst.class ?x51))))))
(assert
 (let ((?x410 ((_ extract 71 64) arg0.image)))
 (let ((?x379 (bvsdiv ?x410 arg1)))
 (let (($x432 (= arg1 (_ bv0 8))))
 (let (($x372 (not $x432)))
 (let (($x35 (and true $x372)))
 (let ((?x386 (ite $x35 ?x379 (_ bv0 8))))
 (= dst.value ?x386))))))))
(assert
 (= dst.invalid (or (= dst.class (_ bv3 2)))))
(assert
 (let (($x10 (= dst.class (_ bv0 2))))
(let (($x412 (= src.class (_ bv0 2))))
(or src.invalid dst.invalid (and (distinct src.class dst.class) true) (and $x412 $x10 (and (distinct src.value dst.value) true))))))
(check-sat)
