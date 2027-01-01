; CHIR translation chir @_CN6corpus9tupleQuotHT2_aaaE tupleQuot
; class 0 return, 1 arithmetic, 2 overflow, 3 incomplete
(set-logic QF_BV)
; benchmark generated from python API
(set-info :status unknown)
(declare-fun arg0.base () (_ BitVec 64))
(declare-fun arg0.image () (_ BitVec 24))
(declare-fun src.class () (_ BitVec 2))
(declare-fun src.value () (_ BitVec 8))
(declare-fun src.invalid () Bool)
(declare-fun dst.class () (_ BitVec 2))
(declare-fun dst.value () (_ BitVec 8))
(declare-fun dst.invalid () Bool)
(assert
 (and (distinct arg0.base (_ bv0 64)) true))
(assert
 (= (bvand arg0.base (_ bv0 64)) (_ bv0 64)))
(assert
 (bvule arg0.base (_ bv18446744073709551612 64)))
(assert
 (let ((?x536 ((_ extract 15 8) arg0.image)))
 (let ((?x854 ((_ extract 7 0) arg0.image)))
 (let ((?x937 (bvadd ?x854 ?x536)))
 (let (($x638 (= ?x937 (_ bv0 8))))
 (let (($x226 (and true $x638)))
 (let (($x679 (and true (not $x638))))
 (let ((?x397 (ite $x679 (_ bv0 2) (ite $x226 (_ bv1 2) (_ bv3 2)))))
 (= src.class ?x397)))))))))
(assert
 (let ((?x536 ((_ extract 15 8) arg0.image)))
 (let ((?x854 ((_ extract 7 0) arg0.image)))
 (let ((?x937 (bvadd ?x854 ?x536)))
 (let ((?x737 ((_ extract 23 16) arg0.image)))
 (let ((?x367 (bvsdiv ?x737 ?x937)))
 (let (($x679 (and true (not (= ?x937 (_ bv0 8))))))
 (let ((?x11 (ite $x679 ?x367 (_ bv0 8))))
 (= src.value ?x11)))))))))
(assert
 (= src.invalid (or (= src.class (_ bv3 2)))))
(assert
 (let ((?x536 ((_ extract 15 8) arg0.image)))
 (let ((?x854 ((_ extract 7 0) arg0.image)))
 (let ((?x937 (bvadd ?x854 ?x536)))
 (let (($x638 (= ?x937 (_ bv0 8))))
 (let (($x226 (and true $x638)))
 (let (($x679 (and true (not $x638))))
 (let ((?x397 (ite $x679 (_ bv0 2) (ite $x226 (_ bv1 2) (_ bv3 2)))))
 (= dst.class ?x397)))))))))
(assert
 (let ((?x536 ((_ extract 15 8) arg0.image)))
 (let ((?x854 ((_ extract 7 0) arg0.image)))
 (let ((?x937 (bvadd ?x854 ?x536)))
 (let ((?x737 ((_ extract 23 16) arg0.image)))
 (let ((?x367 (bvsdiv ?x737 ?x937)))
 (let (($x679 (and true (not (= ?x937 (_ bv0 8))))))
 (let ((?x11 (ite $x679 ?x367 (_ bv0 8))))
 (= dst.value ?x11)))))))))
(assert
 (= dst.invalid (or (= dst.class (_ bv3 2)))))
(assert
 (let (($x15 (= dst.class (_ bv0 2))))
(let (($x732 (= src.class (_ bv0 2))))
(or src.invalid dst.invalid (and (distinct src.class dst.class) true) (and $x732 $x15 (and (distinct src.value dst.value) true))))))
(check-sat)
