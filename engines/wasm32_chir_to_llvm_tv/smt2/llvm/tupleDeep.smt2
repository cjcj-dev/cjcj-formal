; Wasm translation wasm32-js llvm @_CN6corpus9tupleDeepHT1_T1_alET1_siEE tupleDeep
; class 0 return, 1 arithmetic, 2 overflow, 3 incomplete
(set-logic QF_UFBV)
; benchmark generated from python API
(set-info :status unknown)
(declare-fun arg0.base () (_ BitVec 32))
(declare-fun src.class () (_ BitVec 2))
(declare-fun arg0.image () (_ BitVec 192))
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
 (bvule arg0.base (_ bv4294967272 32)))
(assert
 (let ((?x771 (ite true (_ bv0 2) (_ bv3 2))))
 (= src.class ?x771)))
(assert
 (let ((?x1039 ((_ extract 127 64) arg0.image)))
 (let ((?x1073 (bvadd ?x1039 ((_ sign_extend 48) ((_ extract 143 128) arg0.image)))))
 (let ((?x152 (ite true ?x1073 (_ bv0 64))))
 (= src.value ?x152)))))
(assert
 (= src.invalid (or (= src.class (_ bv3 2)))))
(assert
 (let ((?x771 (ite true (_ bv0 2) (_ bv3 2))))
 (= dst.class ?x771)))
(assert
 (let ((?x1039 ((_ extract 127 64) arg0.image)))
 (let ((?x1073 (bvadd ?x1039 ((_ sign_extend 48) ((_ extract 143 128) arg0.image)))))
 (let ((?x152 (ite true ?x1073 (_ bv0 64))))
 (= dst.value ?x152)))))
(assert
 (let (($x365 (and true false)))
 (let (($x106 (and true (and (distinct (bvand (bvadd arg0.base (_ bv16 32)) (_ bv0 32)) (_ bv0 32)) true))))
 (let (($x645 (and true (bvult (bvadd arg0.base (_ bv16 32)) arg0.base))))
 (let (($x908 (and true (and (distinct (bvand (bvadd arg0.base (_ bv8 32)) (_ bv0 32)) (_ bv0 32)) true))))
 (let (($x496 (and true (bvult (bvadd arg0.base (_ bv8 32)) arg0.base))))
 (let (($x613 (and true (bvult (bvadd arg0.base (_ bv0 32)) arg0.base))))
 (let (($x391 (= dst.class (_ bv3 2))))
 (let (($x838 (or $x391 $x365 $x365 $x365 $x613 $x365 $x365 $x365 $x496 $x908 $x365 $x365 $x365 $x645 $x365 $x365 $x365 $x645 $x106 $x365 $x365 $x365 $x365)))
 (= dst.invalid $x838))))))))))
(assert
 (let (($x1924 (= dst.class (_ bv0 2))))
(let (($x722 (= src.class (_ bv0 2))))
(or src.invalid dst.invalid (and (distinct src.class dst.class) true) (and $x722 $x1924 (and (distinct src.value dst.value) true))))))
(check-sat)
