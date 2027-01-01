; Wasm translation wasm32-js llvm @_CN6corpus8cellReadHCNY_4CellIlE object_header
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
 (let ((?x72 (ite true (_ bv0 2) (_ bv3 2))))
 (= src.class ?x72)))
(assert
 (let ((?x117 ((_ extract 127 64) arg0.image)))
 (let ((?x87 (bvadd ?x117 (_ bv2 64))))
 (let ((?x218 (ite true ?x87 (_ bv0 64))))
 (= src.value ?x218)))))
(assert
 (= src.invalid (or (= src.class (_ bv3 2)))))
(assert
 (let ((?x72 (ite true (_ bv0 2) (_ bv3 2))))
 (= dst.class ?x72)))
(assert
 (let ((?x52 ((_ extract 95 32) arg0.image)))
 (let ((?x115 (bvadd ?x52 (_ bv2 64))))
 (let ((?x138 (ite true ?x115 (_ bv0 64))))
 (= dst.value ?x138)))))
(assert
 (let (($x17 (and true false)))
 (let (($x228 (and true (and (distinct (bvand (bvadd arg0.base (_ bv4 32)) (_ bv0 32)) (_ bv0 32)) true))))
 (let (($x226 (and true (bvult (bvadd arg0.base (_ bv4 32)) arg0.base))))
 (let (($x75 (= dst.class (_ bv3 2))))
 (= dst.invalid (or $x75 $x17 $x17 $x17 $x17 $x226 $x228 $x17 $x17 $x17 $x17)))))))
(assert
 (let (($x125 (= dst.class (_ bv0 2))))
 (let (($x39 (= src.class (_ bv0 2))))
 (or src.invalid dst.invalid (and (distinct src.class dst.class) true) (and $x39 $x125 (and (distinct src.value dst.value) true))))))
(assert
 (not src.invalid))
(assert
 (and (distinct dst.class (_ bv3 2)) true))
(check-sat)
(get-model)
