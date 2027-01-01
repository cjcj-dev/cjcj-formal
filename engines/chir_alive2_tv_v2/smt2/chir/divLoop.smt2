; CHIR translation chir @_CN6corpus7divLoopHss divLoop
; class 0 return, 1 arithmetic, 2 overflow, 3 incomplete
(set-logic QF_BV)
; benchmark generated from python API
(set-info :status unknown)
(declare-fun arg1 () (_ BitVec 16))
(declare-fun src.class () (_ BitVec 2))
(declare-fun arg0 () (_ BitVec 16))
(declare-fun src.value () (_ BitVec 16))
(declare-fun src.invalid () Bool)
(declare-fun dst.class () (_ BitVec 2))
(declare-fun dst.value () (_ BitVec 16))
(declare-fun dst.invalid () Bool)
(assert
 (let (($x326 (= arg1 (_ bv0 16))))
 (let (($x319 (and true $x326)))
 (let ((?x666 (ite $x319 (_ bv1 2) (_ bv3 2))))
 (let (($x381 (not $x326)))
 (let (($x434 (and $x381 $x326)))
 (let ((?x285 (ite $x381 (_ bv0 2) (ite $x434 (_ bv1 2) ?x666))))
 (= src.class ?x285))))))))
(assert
 (let ((?x441 (bvsdiv arg0 arg1)))
 (let ((?x414 (bvsdiv ?x441 arg1)))
 (let (($x326 (= arg1 (_ bv0 16))))
 (let (($x381 (not $x326)))
 (let ((?x530 (ite $x381 ?x414 (_ bv0 16))))
 (= src.value ?x530)))))))
(assert
 (= src.invalid (or (= src.class (_ bv3 2)))))
(assert
 (let (($x326 (= arg1 (_ bv0 16))))
 (let (($x319 (and true $x326)))
 (let ((?x666 (ite $x319 (_ bv1 2) (_ bv3 2))))
 (let (($x381 (not $x326)))
 (let (($x434 (and $x381 $x326)))
 (let ((?x285 (ite $x381 (_ bv0 2) (ite $x434 (_ bv1 2) ?x666))))
 (= dst.class ?x285))))))))
(assert
 (let ((?x441 (bvsdiv arg0 arg1)))
 (let ((?x414 (bvsdiv ?x441 arg1)))
 (let (($x326 (= arg1 (_ bv0 16))))
 (let (($x381 (not $x326)))
 (let ((?x530 (ite $x381 ?x414 (_ bv0 16))))
 (= dst.value ?x530)))))))
(assert
 (= dst.invalid (or (= dst.class (_ bv3 2)))))
(assert
 (let (($x637 (= dst.class (_ bv0 2))))
(let (($x316 (= src.class (_ bv0 2))))
(or src.invalid dst.invalid (and (distinct src.class dst.class) true) (and $x316 $x637 (and (distinct src.value dst.value) true))))))
(check-sat)
