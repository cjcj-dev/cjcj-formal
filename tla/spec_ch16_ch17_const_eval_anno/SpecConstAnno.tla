------------------------- MODULE SpecConstAnno -------------------------
EXTENDS Naturals
CONSTANT Fault
VARIABLES request, phase, ok
vars == <<request, phase, ok>>

\* The last two columns summarize independent subtrees or obligations.
\* Var: place, initialized, expression, value produced
\* Expr: form, in const function, left/base legal, remaining children legal
\* Func: owner, has const init, body pure, conflicting modifier
\* Init: owner, super call, const field defaults, writes only own fields
\* Meta: declaration, has const init, target typed, target elements constant
\* Apply: site, restriction, selected const init, all arguments constant
\* Eval: outcome, policy, operands legal, recovered ordinary exception
Places == {"global","static","local","instance","extend"}
Forms == {"literal","tuple","varray","array","interpolation","name","param",
          "this","super","lambda","call","ordinaryCall","enum","memberCall",
          "op","control","field","property","tupleIndex","varrayIndex","effect"}
Owners == {"global","static","class","struct","scalar","enum","interface"}
Parents == {"none","Object","explicitConst","implicitConst","ordinary","missing"}
Definitions == {"class","struct","enum","interface","open","abstract","sealed","function"}
Targets == {"Type","Parameter","Init","MemberProperty","MemberFunction",
            "MemberVariable","EnumConstructor","GlobalFunction","GlobalVariable","Extension"}
\* "omitted" is a sentinel, never an AnnotationKind.
Masks == {{}, {"omitted"}, Targets, {"Init","Type"}} \cup {{t}: t \in Targets}
Cases == ({"Var"} \X Places \X BOOLEAN \X BOOLEAN \X BOOLEAN)
    \cup ({"Expr"} \X Forms \X BOOLEAN \X BOOLEAN \X BOOLEAN)
    \cup ({"Func"} \X Owners \X BOOLEAN \X BOOLEAN \X BOOLEAN)
    \cup ({"Init"} \X {"class","classVar","struct","structVar"} \X Parents \X BOOLEAN \X BOOLEAN)
    \cup ({"Meta"} \X Definitions \X BOOLEAN \X BOOLEAN \X BOOLEAN)
    \cup ({"Apply"} \X (Targets \cup {"local","expression"}) \X Masks \X BOOLEAN \X BOOLEAN)
    \cup ({"Eval"} \X {"value","overflow","exception"} \X {"throw","wrap","saturate"} \X BOOLEAN \X BOOLEAN)

\* Denotational judgment on a complete request (Ch16, Ch17 and Ch4 arithmetic).
Legal(r) ==
    LET k == r[2] a == r[3] b == r[4] c == r[5] IN
    CASE r[1] = "Var" -> k \in {"global","local","static"} /\ a /\ b /\ c
      [] r[1] = "Expr" ->
          b /\ c /\ (k \in {"literal","tuple","varray","name","lambda","call",
                            "enum","memberCall","op","control","field","tupleIndex"}
                     \/ (a /\ k \in {"param","this","super"}))
      [] r[1] = "Func" -> b /\ (k \in {"global","static","scalar","enum","interface"} \/ (a /\ ~c))
      [] r[1] = "Init" -> b /\ c /\ (k \in {"struct","structVar"} \/
                            (k = "class" /\ a \in {"none","Object","explicitConst","implicitConst"}))
      [] r[1] = "Meta" -> k = "class" /\ a /\ b /\ c
      [] r[1] = "Apply" -> b /\ c /\ k \in (IF a = {"omitted"} THEN Targets ELSE a)
      [] r[1] = "Eval" -> b /\ (k = "value" \/ (k = "overflow" /\ a # "throw")
                                          \/ (k = "exception" /\ c))

\* Operational checker. Reject bad shapes before evaluating dependents.
Shape(r) ==
    LET k == r[2] a == r[3] IN
    CASE r[1] = "Var" -> a /\ k \notin {"instance","extend"}
      [] r[1] = "Expr" -> (Fault = 3 /\ k = "property") \/
                          (k \notin {"array","interpolation","ordinaryCall","property","varrayIndex","effect"}
                          /\ (k \in {"param","this","super"} => a)
                          /\ ~(Fault = 4 /\ k = "tuple"))
      [] r[1] = "Func" -> k \in {"class","struct"} => a
      [] r[1] = "Init" -> k # "classVar" /\ (k = "class" => a \notin {"ordinary","missing"})
      [] r[1] = "Meta" -> a /\ k \notin {"struct","enum","interface","open","abstract","sealed","function"}
      [] r[1] = "Apply" -> k \notin {"local","expression"} /\
                           ("omitted" \in a \/ k \in a \/ (Fault = 1 /\ a = {}))
      [] r[1] = "Eval" -> ~(k = "overflow" /\ a = "throw")

Finish(r) ==
    /\ r[4]
    /\ CASE r[1] = "Func" -> ~(r[2] \in {"struct","class"} /\ r[5])
         [] r[1] = "Eval" -> r[2] = "exception" => r[5]
         [] r[1] = "Apply" -> r[5] /\ ~(Fault = 2 /\ r[2] = "Parameter")
         [] OTHER -> r[5]

Init == request \in Cases /\ phase = 0 /\ ok = TRUE
Next == /\ UNCHANGED request
        /\ CASE phase = 0 -> phase' = 1 /\ ok' = Shape(request)
             [] phase = 1 -> phase' = 2 /\ ok' = (ok /\ Finish(request))
             [] OTHER -> UNCHANGED <<phase, ok>>
TypeOK == phase \in 0..2 /\ ok \in BOOLEAN
Soundness == (phase = 2 /\ ok) => Legal(request)
Completeness == (phase = 2 /\ Legal(request)) => ok
=============================================================================
