; Wasm translation wasm32-js llvm @_CN6corpus9lookupKeyHCNac7HashMapIliEl lookupKey
; class 0 return, 1 arithmetic, 2 overflow, 3 incomplete
(set-logic QF_UFBV)
; benchmark generated from python API
(set-info :status unknown)
(declare-fun arg0.map () (_ BitVec 32))
(declare-fun map.none ((_ BitVec 32) (_ BitVec 64)) (_ BitVec 1))
(declare-fun arg1 () (_ BitVec 64))
(declare-fun src.class () (_ BitVec 2))
(declare-fun map.payload ((_ BitVec 32) (_ BitVec 64)) (_ BitVec 32))
(declare-fun src.value () (_ BitVec 32))
(declare-fun src.invalid () Bool)
(declare-fun dst.class () (_ BitVec 2))
(declare-fun dst.value () (_ BitVec 32))
(declare-fun dst.invalid () Bool)
(assert
 (and (distinct arg0.map (_ bv0 32)) true))
(assert
 (= (bvand arg0.map (_ bv7 32)) (_ bv0 32)))
(assert
 (bvule arg0.map (_ bv4294967232 32)))
(assert
 (let ((?x186 (map.none arg0.map arg1)))
 (let (($x304 (= ?x186 (_ bv0 1))))
 (let ((?x310 (ite $x304 (_ bv0 2) (ite (not $x304) (_ bv0 2) (_ bv3 2)))))
 (= src.class ?x310)))))
(assert
 (let ((?x320 (map.payload arg0.map arg1)))
 (let ((?x186 (map.none arg0.map arg1)))
 (let (($x304 (= ?x186 (_ bv0 1))))
 (let ((?x22 (ite $x304 ?x320 (ite (not $x304) (_ bv4294967295 32) (_ bv0 32)))))
 (= src.value ?x22))))))
(assert
 (let ((?x186 (map.none arg0.map arg1)))
 (let (($x304 (= ?x186 (_ bv0 1))))
 (let (($x296 (and $x304 (and (distinct ?x186 (_ bv0 1)) true))))
 (let (($x146 (= src.class (_ bv3 2))))
 (= src.invalid (or $x146 $x296)))))))
(assert
 (let ((?x186 (map.none arg0.map arg1)))
 (let (($x304 (= ?x186 (_ bv0 1))))
 (let ((?x310 (ite $x304 (_ bv0 2) (ite (not $x304) (_ bv0 2) (_ bv3 2)))))
 (= dst.class ?x310)))))
(assert
 (let ((?x320 (map.payload arg0.map arg1)))
 (let ((?x186 (map.none arg0.map arg1)))
 (let (($x304 (= ?x186 (_ bv0 1))))
 (let ((?x22 (ite $x304 ?x320 (ite (not $x304) (_ bv4294967295 32) (_ bv0 32)))))
 (= dst.value ?x22))))))
(assert
 (let ((?x186 (map.none arg0.map arg1)))
 (let (($x304 (= ?x186 (_ bv0 1))))
 (let (($x80 (and $x304 false)))
 (let (($x33 (not $x304)))
 (let (($x72 (and $x304 $x33)))
 (let (($x41 (and $x33 false)))
 (let (($x359 (and true false)))
 (let (($x111 (= dst.class (_ bv3 2))))
 (let (($x210 (or $x111 $x359 $x359 $x359 $x359 $x359 $x359 $x359 $x359 $x359 $x41 $x41 $x41 $x41 $x41 $x41 $x41 $x41 $x80 $x80 $x80 $x80 $x80 $x72 $x80 $x80 $x80 $x80 $x80 $x80 $x80 $x80)))
 (= dst.invalid $x210)))))))))))
(assert
 (let (($x55 (= dst.class (_ bv0 2))))
(let (($x338 (= src.class (_ bv0 2))))
(or src.invalid dst.invalid (and (distinct src.class dst.class) true) (and $x338 $x55 (and (distinct src.value dst.value) true))))))
(check-sat)
