; CHIR translation llvm @_CN6corpus8tupleMixHT1_iT1_siEE tupleMix
; class 0 return, 1 arithmetic, 2 overflow, 3 incomplete
(set-logic QF_BV)
; benchmark generated from python API
(set-info :status unknown)
(declare-fun arg0.base () (_ BitVec 64))
(declare-fun src.class () (_ BitVec 2))
(declare-fun arg0.image () (_ BitVec 96))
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
 (bvule arg0.base (_ bv18446744073709551603 64)))
(assert
 (let ((?x161 (ite true (_ bv0 2) (_ bv3 2))))
 (= src.class ?x161)))
(assert
 (let ((?x701 ((_ extract 95 64) arg0.image)))
 (let ((?x915 ((_ extract 31 0) arg0.image)))
 (let ((?x770 (bvxor ?x915 ?x701)))
 (let ((?x338 (ite true ?x770 (_ bv0 32))))
 (= src.value ?x338))))))
(assert
 (= src.invalid (or (= src.class (_ bv3 2)))))
(assert
 (let ((?x161 (ite true (_ bv0 2) (_ bv3 2))))
 (= dst.class ?x161)))
(assert
 (let ((?x701 ((_ extract 95 64) arg0.image)))
 (let ((?x915 ((_ extract 31 0) arg0.image)))
 (let ((?x770 (bvxor ?x915 ?x701)))
 (let ((?x338 (ite true ?x770 (_ bv0 32))))
 (= dst.value ?x338))))))
(assert
 (let (($x494 (and true false)))
 (let (($x760 (and true (and (distinct (bvand (bvadd arg0.base (_ bv8 64)) (_ bv0 64)) (_ bv0 64)) true))))
 (let (($x361 (and true (and (distinct (bvand (bvadd arg0.base (_ bv0 64)) (_ bv0 64)) (_ bv0 64)) true))))
 (let (($x737 (= dst.class (_ bv3 2))))
 (= dst.invalid (or $x737 $x494 $x361 $x494 $x494 $x760 $x494 $x494)))))))
(assert
 (let (($x937 (= dst.class (_ bv0 2))))
(let (($x679 (= src.class (_ bv0 2))))
(or src.invalid dst.invalid (and (distinct src.class dst.class) true) (and $x679 $x937 (and (distinct src.value dst.value) true))))))
(check-sat)
