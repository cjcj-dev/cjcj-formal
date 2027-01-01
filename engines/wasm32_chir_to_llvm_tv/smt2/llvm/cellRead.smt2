; Wasm translation wasm32-js llvm @_CN6corpus8cellReadHCNY_4CellIlE cellRead
; class 0 return, 1 arithmetic, 2 overflow, 3 incomplete
(set-logic QF_UFBV)
; benchmark generated from python API
(set-info :status unknown)
(declare-fun arg0.base () (_ BitVec 32))
(declare-fun src.class () (_ BitVec 2))
(declare-fun arg0.image () (_ BitVec 128))
(declare-fun src.value () (_ BitVec 64))
(declare-fun src.invalid () Bool)
(declare-fun dst.class () (_ BitVec 2))
(declare-fun dst.value () (_ BitVec 64))
(declare-fun dst.invalid () Bool)
(assert
 (and (distinct arg0.base (_ bv0 32)) true))
(assert
 (= (bvand arg0.base (_ bv7 32)) (_ bv0 32)))
(assert
 (bvule arg0.base (_ bv4294967280 32)))
(assert
 (let ((?x33 (ite true (_ bv0 2) (_ bv3 2))))
 (= src.class ?x33)))
(assert
 (let ((?x117 ((_ extract 127 64) arg0.image)))
 (let ((?x87 (bvadd ?x117 (_ bv2 64))))
 (let ((?x22 (ite true ?x87 (_ bv0 64))))
 (= src.value ?x22)))))
(assert
 (= src.invalid (or (= src.class (_ bv3 2)))))
(assert
 (let ((?x33 (ite true (_ bv0 2) (_ bv3 2))))
 (= dst.class ?x33)))
(assert
 (let ((?x117 ((_ extract 127 64) arg0.image)))
 (let ((?x87 (bvadd ?x117 (_ bv2 64))))
 (let ((?x22 (ite true ?x87 (_ bv0 64))))
 (= dst.value ?x22)))))
(assert
 (let (($x17 (and true false)))
 (let (($x210 (and true (and (distinct (bvand (bvadd arg0.base (_ bv8 32)) (_ bv0 32)) (_ bv0 32)) true))))
 (let (($x281 (and true (bvult (bvadd arg0.base (_ bv8 32)) arg0.base))))
 (let (($x60 (= dst.class (_ bv3 2))))
 (= dst.invalid (or $x60 $x17 $x17 $x17 $x17 $x281 $x210 $x17 $x17 $x17 $x17)))))))
(assert
 (let (($x124 (= dst.class (_ bv0 2))))
(let (($x63 (= src.class (_ bv0 2))))
(or src.invalid dst.invalid (and (distinct src.class dst.class) true) (and $x63 $x124 (and (distinct src.value dst.value) true))))))
(check-sat)
