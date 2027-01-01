; Wasm translation wasm32-js llvm @_CN6corpus11containsKeyHCNac7HashMapIliEl containsKey
; class 0 return, 1 arithmetic, 2 overflow, 3 incomplete
(set-logic QF_UFBV)
; benchmark generated from python API
(set-info :status unknown)
(declare-fun arg0.map () (_ BitVec 32))
(declare-fun src.class () (_ BitVec 2))
(declare-fun map.none ((_ BitVec 32) (_ BitVec 64)) (_ BitVec 1))
(declare-fun arg1 () (_ BitVec 64))
(declare-fun src.value () (_ BitVec 1))
(declare-fun src.invalid () Bool)
(declare-fun dst.class () (_ BitVec 2))
(declare-fun dst.value () (_ BitVec 1))
(declare-fun dst.invalid () Bool)
(assert
 (and (distinct arg0.map (_ bv0 32)) true))
(assert
 (= (bvand arg0.map (_ bv7 32)) (_ bv0 32)))
(assert
 (bvule arg0.map (_ bv4294967232 32)))
(assert
 (let ((?x74 (ite true (_ bv0 2) (_ bv3 2))))
 (= src.class ?x74)))
(assert
 (let ((?x307 (bvnot (map.none arg0.map arg1))))
 (let ((?x323 (ite true ?x307 (_ bv0 1))))
 (= src.value ?x323))))
(assert
 (= src.invalid (or (= src.class (_ bv3 2)))))
(assert
 (let ((?x74 (ite true (_ bv0 2) (_ bv3 2))))
 (= dst.class ?x74)))
(assert
 (let ((?x307 (bvnot (map.none arg0.map arg1))))
 (let ((?x323 (ite true ?x307 (_ bv0 1))))
 (= dst.value ?x323))))
(assert
 (let (($x17 (and true false)))
 (let (($x354 (= dst.class (_ bv3 2))))
 (= dst.invalid (or $x354 $x17 $x17 $x17 $x17)))))
(assert
 (let (($x355 (= dst.class (_ bv0 2))))
(let (($x362 (= src.class (_ bv0 2))))
(or src.invalid dst.invalid (and (distinct src.class dst.class) true) (and $x362 $x355 (and (distinct src.value dst.value) true))))))
(check-sat)
