; Wasm translation wasm32-js llvm @_CN6corpus8hashPairHll hasher_word
; class 0 return, 1 arithmetic, 2 overflow, 3 incomplete
(set-logic QF_UFBV)
; benchmark generated from python API
(set-info :status unknown)
(declare-fun src.class () (_ BitVec 2))
(declare-fun hasher.write ((_ BitVec 64) (_ BitVec 64)) (_ BitVec 64))
(declare-fun arg1 () (_ BitVec 64))
(declare-fun arg0 () (_ BitVec 64))
(declare-fun src.value () (_ BitVec 64))
(declare-fun src.invalid () Bool)
(declare-fun dst.class () (_ BitVec 2))
(declare-fun dst.value () (_ BitVec 64))
(declare-fun dst.invalid () Bool)
(assert
 (let ((?x273 (ite true (_ bv0 2) (_ bv3 2))))
 (= src.class ?x273)))
(assert
 (let ((?x90 (hasher.write (_ bv0 64) arg0)))
 (let ((?x122 (hasher.write ?x90 arg1)))
 (let ((?x354 (ite true ?x122 (_ bv0 64))))
 (= src.value ?x354)))))
(assert
 (= src.invalid (or (= src.class (_ bv3 2)))))
(assert
 (let ((?x273 (ite true (_ bv0 2) (_ bv3 2))))
 (= dst.class ?x273)))
(assert
 (let ((?x90 (hasher.write (_ bv0 64) arg0)))
 (let ((?x211 (hasher.write ?x90 arg0)))
 (let ((?x147 (ite true ?x211 (_ bv0 64))))
 (= dst.value ?x147)))))
(assert
 (let (($x359 (and true false)))
 (let (($x68 (= dst.class (_ bv3 2))))
 (let (($x55 (or $x68 $x359 $x359 $x359 $x359 $x359 $x359 $x359 $x359 $x359 $x359 $x359 $x359 $x359 $x359 $x359 $x359 $x359 $x359 $x359 $x359 $x359 $x359 $x359 $x359 $x359 $x359 $x359 $x359 $x359 $x359 $x359 $x359 $x359 $x359 $x359 $x359 $x359 $x359 $x359)))
 (= dst.invalid $x55)))))
(assert
 (let (($x112 (= dst.class (_ bv0 2))))
 (let (($x146 (= src.class (_ bv0 2))))
 (or src.invalid dst.invalid (and (distinct src.class dst.class) true) (and $x146 $x112 (and (distinct src.value dst.value) true))))))
(assert
 (not src.invalid))
(assert
 (and (distinct dst.class (_ bv3 2)) true))
(check-sat)
(get-model)
