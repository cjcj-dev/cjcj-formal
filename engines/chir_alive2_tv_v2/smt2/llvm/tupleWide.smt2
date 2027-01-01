; CHIR translation llvm @_CN6corpus9tupleWideHT2_htjE tupleWide
; class 0 return, 1 arithmetic, 2 overflow, 3 incomplete
(set-logic QF_BV)
; benchmark generated from python API
(set-info :status unknown)
(declare-fun arg0.base () (_ BitVec 64))
(declare-fun src.class () (_ BitVec 2))
(declare-fun arg0.image () (_ BitVec 64))
(declare-fun src.value () (_ BitVec 64))
(declare-fun src.invalid () Bool)
(declare-fun dst.class () (_ BitVec 2))
(declare-fun dst.value () (_ BitVec 64))
(declare-fun dst.invalid () Bool)
(assert
 (and (distinct arg0.base (_ bv0 64)) true))
(assert
 (= (bvand arg0.base (_ bv3 64)) (_ bv0 64)))
(assert
 (bvule arg0.base (_ bv18446744073709551607 64)))
(assert
 (let (($x559 (and true (not (bvuge (_ bv32 64) (_ bv64 64))))))
 (let ((?x570 (ite $x559 (_ bv0 2) (ite (and true (bvuge (_ bv32 64) (_ bv64 64))) (_ bv1 2) (_ bv3 2)))))
 (= src.class ?x570))))
(assert
 (let ((?x725 (bvor (bvshl ((_ zero_extend 32) ((_ extract 63 32) arg0.image)) (_ bv32 64)) ((_ zero_extend 56) ((_ extract 7 0) arg0.image)))))
 (let (($x559 (and true (not (bvuge (_ bv32 64) (_ bv64 64))))))
 (let ((?x174 (ite $x559 ?x725 (_ bv0 64))))
 (= src.value ?x174)))))
(assert
 (= src.invalid (or (= src.class (_ bv3 2)))))
(assert
 (let ((?x479 (ite true (_ bv0 2) (_ bv3 2))))
 (= dst.class ?x479)))
(assert
 (let ((?x725 (bvor (bvshl ((_ zero_extend 32) ((_ extract 63 32) arg0.image)) (_ bv32 64)) ((_ zero_extend 56) ((_ extract 7 0) arg0.image)))))
 (let ((?x824 (ite true ?x725 (_ bv0 64))))
 (= dst.value ?x824))))
(assert
 (let (($x494 (and true false)))
 (let (($x361 (and true (and (distinct (bvand (bvadd arg0.base (_ bv0 64)) (_ bv0 64)) (_ bv0 64)) true))))
 (let (($x261 (bvuge (_ bv32 64) (_ bv64 64))))
 (let (($x435 (and true $x261)))
 (let (($x587 (and true (and (distinct (bvand (bvadd arg0.base (_ bv4 64)) (_ bv0 64)) (_ bv0 64)) true))))
 (let (($x149 (= dst.class (_ bv3 2))))
 (= dst.invalid (or $x149 $x494 $x587 $x435 $x494 $x361 $x494 $x494)))))))))
(assert
 (let (($x690 (= dst.class (_ bv0 2))))
(let (($x420 (= src.class (_ bv0 2))))
(or src.invalid dst.invalid (and (distinct src.class dst.class) true) (and $x420 $x690 (and (distinct src.value dst.value) true))))))
(check-sat)
