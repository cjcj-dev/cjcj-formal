; Wasm translation wasm32-js llvm @_CN6corpus8hashPairHll hashPair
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
 (let ((?x275 (ite true (_ bv0 2) (_ bv3 2))))
 (= src.class ?x275)))
(assert
 (let ((?x122 (hasher.write (hasher.write (_ bv0 64) arg0) arg1)))
 (let ((?x147 (ite true ?x122 (_ bv0 64))))
 (= src.value ?x147))))
(assert
 (= src.invalid (or (= src.class (_ bv3 2)))))
(assert
 (let ((?x275 (ite true (_ bv0 2) (_ bv3 2))))
 (= dst.class ?x275)))
(assert
 (let ((?x122 (hasher.write (hasher.write (_ bv0 64) arg0) arg1)))
 (let ((?x147 (ite true ?x122 (_ bv0 64))))
 (= dst.value ?x147))))
(assert
 (let (($x359 (and true false)))
 (let (($x164 (= dst.class (_ bv3 2))))
 (let (($x165 (or $x164 $x359 $x359 $x359 $x359 $x359 $x359 $x359 $x359 $x359 $x359 $x359 $x359 $x359 $x359 $x359 $x359 $x359 $x359 $x359 $x359 $x359 $x359 $x359 $x359 $x359 $x359 $x359 $x359 $x359 $x359 $x359 $x359 $x359 $x359 $x359 $x359 $x359 $x359 $x359)))
 (= dst.invalid $x165)))))
(assert
 (let (($x111 (= dst.class (_ bv0 2))))
(let (($x274 (= src.class (_ bv0 2))))
(or src.invalid dst.invalid (and (distinct src.class dst.class) true) (and $x274 $x111 (and (distinct src.value dst.value) true))))))
(check-sat)
