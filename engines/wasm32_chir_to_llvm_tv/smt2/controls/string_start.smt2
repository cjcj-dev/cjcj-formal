; Wasm translation wasm32-js llvm @_CN6corpus10byteLengthHRNat6StringE string_start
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
 (let ((?x222 (ite true (_ bv0 2) (_ bv3 2))))
 (= src.class ?x222)))
(assert
 (let ((?x165 ((_ extract 95 64) arg0.image)))
 (let ((?x274 ((_ zero_extend 32) ?x165)))
 (let ((?x131 (ite true ?x274 (_ bv0 64))))
 (= src.value ?x131)))))
(assert
 (= src.invalid (or (= src.class (_ bv3 2)))))
(assert
 (let ((?x222 (ite true (_ bv0 2) (_ bv3 2))))
 (= dst.class ?x222)))
(assert
 (let ((?x207 ((_ extract 63 32) arg0.image)))
 (let ((?x93 ((_ zero_extend 32) ?x207)))
 (let ((?x22 (ite true ?x93 (_ bv0 64))))
 (= dst.value ?x22)))))
(assert
 (let (($x17 (and true false)))
 (let (($x228 (and true (and (distinct (bvand (bvadd arg0.base (_ bv4 32)) (_ bv0 32)) (_ bv0 32)) true))))
 (let (($x226 (and true (bvult (bvadd arg0.base (_ bv4 32)) arg0.base))))
 (let (($x99 (= dst.class (_ bv3 2))))
 (= dst.invalid (or $x99 $x17 $x17 $x17 $x226 $x228 $x17 $x17 $x17 $x17)))))))
(assert
 (let (($x117 (= dst.class (_ bv0 2))))
 (let (($x58 (= src.class (_ bv0 2))))
 (or src.invalid dst.invalid (and (distinct src.class dst.class) true) (and $x58 $x117 (and (distinct src.value dst.value) true))))))
(assert
 (not src.invalid))
(assert
 (and (distinct dst.class (_ bv3 2)) true))
(check-sat)
(get-model)
