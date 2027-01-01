; Wasm translation wasm32-js llvm @_CN6corpus10byteLengthHRNat6StringE byteLength
; class 0 return, 1 arithmetic, 2 overflow, 3 incomplete
(set-logic QF_UFBV)
; benchmark generated from python API
(set-info :status unknown)
(declare-fun arg0.base () (_ BitVec 32))
(declare-fun src.class () (_ BitVec 2))
(declare-fun arg0.image () (_ BitVec 96))
(declare-fun src.value () (_ BitVec 64))
(declare-fun src.invalid () Bool)
(declare-fun dst.class () (_ BitVec 2))
(declare-fun dst.value () (_ BitVec 64))
(declare-fun dst.invalid () Bool)
(assert
 (and (distinct arg0.base (_ bv0 32)) true))
(assert
 (= (bvand arg0.base (_ bv3 32)) (_ bv0 32)))
(assert
 (bvule arg0.base (_ bv4294967284 32)))
(assert
 (let ((?x125 (ite true (_ bv0 2) (_ bv3 2))))
 (= src.class ?x125)))
(assert
 (let ((?x165 ((_ extract 95 64) arg0.image)))
 (let ((?x274 ((_ zero_extend 32) ?x165)))
 (let ((?x32 (ite true ?x274 (_ bv0 64))))
 (= src.value ?x32)))))
(assert
 (= src.invalid (or (= src.class (_ bv3 2)))))
(assert
 (let ((?x125 (ite true (_ bv0 2) (_ bv3 2))))
 (= dst.class ?x125)))
(assert
 (let ((?x165 ((_ extract 95 64) arg0.image)))
 (let ((?x274 ((_ zero_extend 32) ?x165)))
 (let ((?x32 (ite true ?x274 (_ bv0 64))))
 (= dst.value ?x32)))))
(assert
 (let (($x17 (and true false)))
 (let (($x281 (and true (and (distinct (bvand (bvadd arg0.base (_ bv8 32)) (_ bv0 32)) (_ bv0 32)) true))))
 (let (($x278 (and true (bvult (bvadd arg0.base (_ bv8 32)) arg0.base))))
 (let (($x33 (= dst.class (_ bv3 2))))
 (= dst.invalid (or $x33 $x17 $x17 $x17 $x278 $x281 $x17 $x17 $x17 $x17)))))))
(assert
 (let (($x41 (= dst.class (_ bv0 2))))
(let (($x132 (= src.class (_ bv0 2))))
(or src.invalid dst.invalid (and (distinct src.class dst.class) true) (and $x132 $x41 (and (distinct src.value dst.value) true))))))
(check-sat)
