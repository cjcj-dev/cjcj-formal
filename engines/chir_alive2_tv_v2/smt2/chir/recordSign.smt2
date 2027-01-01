; CHIR translation chir @_CN6corpus10recordSignHRNY_6RecordE recordSign
; class 0 return, 1 arithmetic, 2 overflow, 3 incomplete
(set-logic QF_BV)
; benchmark generated from python API
(set-info :status unknown)
(declare-fun arg0.base () (_ BitVec 64))
(declare-fun arg0.image () (_ BitVec 192))
(declare-fun src.class () (_ BitVec 2))
(declare-fun src.value () (_ BitVec 1))
(declare-fun src.invalid () Bool)
(declare-fun dst.class () (_ BitVec 2))
(declare-fun dst.value () (_ BitVec 1))
(declare-fun dst.invalid () Bool)
(assert
 (and (distinct arg0.base (_ bv0 64)) true))
(assert
 (= (bvand arg0.base (_ bv7 64)) (_ bv0 64)))
(assert
 (bvule arg0.base (_ bv18446744073709551591 64)))
(assert
 (let ((?x252 ((_ extract 7 0) arg0.image)))
 (let (($x185 (bvsle (_ bv0 8) ?x252)))
 (let ((?x263 (ite $x185 (_ bv0 2) (_ bv3 2))))
 (let (($x54 (not $x185)))
 (let ((?x484 (ite $x54 (_ bv0 2) ?x263)))
 (= src.class ?x484)))))))
(assert
 (let ((?x543 ((_ extract 143 128) arg0.image)))
 (let (($x82 (bvsle (_ bv0 16) ?x543)))
 (let ((?x161 (ite $x82 (_ bv1 1) (_ bv0 1))))
 (let ((?x252 ((_ extract 7 0) arg0.image)))
 (let (($x185 (bvsle (_ bv0 8) ?x252)))
 (let (($x54 (not $x185)))
 (let ((?x105 (ite $x54 ?x161 (ite $x185 (_ bv0 1) (_ bv0 1)))))
 (= src.value ?x105)))))))))
(assert
 (= src.invalid (or (= src.class (_ bv3 2)))))
(assert
 (let ((?x252 ((_ extract 7 0) arg0.image)))
 (let (($x185 (bvsle (_ bv0 8) ?x252)))
 (let ((?x263 (ite $x185 (_ bv0 2) (_ bv3 2))))
 (let (($x54 (not $x185)))
 (let ((?x484 (ite $x54 (_ bv0 2) ?x263)))
 (= dst.class ?x484)))))))
(assert
 (let ((?x543 ((_ extract 143 128) arg0.image)))
 (let (($x82 (bvsle (_ bv0 16) ?x543)))
 (let ((?x161 (ite $x82 (_ bv1 1) (_ bv0 1))))
 (let ((?x252 ((_ extract 7 0) arg0.image)))
 (let (($x185 (bvsle (_ bv0 8) ?x252)))
 (let (($x54 (not $x185)))
 (let ((?x105 (ite $x54 ?x161 (ite $x185 (_ bv0 1) (_ bv0 1)))))
 (= dst.value ?x105)))))))))
(assert
 (= dst.invalid (or (= dst.class (_ bv3 2)))))
(assert
 (let (($x496 (= dst.class (_ bv0 2))))
(let (($x195 (= src.class (_ bv0 2))))
(or src.invalid dst.invalid (and (distinct src.class dst.class) true) (and $x195 $x496 (and (distinct src.value dst.value) true))))))
(check-sat)
