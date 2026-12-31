-------------------------- MODULE SpecInteropC --------------------------
EXTENDS Naturals, FiniteSets
CONSTANT Mutation
VARIABLES known, phase, rule, flags, accepted, live
vars == <<known, phase, rule, flags, accepted, live>>

\* Chapter_13_Interop.md, Type Mapping and CType Interface.
\* Ground instances, with dependencies from element, field and signature slots.
\* Unit is a CType. An illegal placement is a separate use-site error.
\* va is VArray<Int32,N>. ptrVA is its pointer. pair and table are
\* structs, callback is CFunc<(pair)->Unit>, handle is CPointer<table>.
Seed == {"Int8","UInt8","Int16","UInt16","Int32","UInt32","Int64","UInt64",
         "IntNative","UIntNative","Float32","Float64","Bool","Unit","CString"}
Edges == [ptr |-> {"Unit"}, badPtr |-> {"Array"}, va |-> {"Int32"},
          badVA |-> {"CType"}, ptrVA |-> {"va"}, nested |-> {"badPtr"},
          pair |-> {"ptr","va"}, empty |-> {}, badField |-> {"function"},
          callback |-> {"pair","Unit"}, badSig |-> {"nested","Unit"},
          table |-> {"callback"}, handle |-> {"table"}]
Universe == Seed \cup DOMAIN Edges \cup {"Array","CType","function","plainStruct"}
\* Independent enumeration by valid derivations, including an empty struct.
Denotes == {"Bool","Unit","CString","Float32","Float64","IntNative","UIntNative",
            "Int8","Int16","Int32","Int64","UInt8","UInt16","UInt32","UInt64"} \cup {"ptr","va","ptrVA","pair","empty","callback","table","handle"}
Grow(s) == s \cup {t \in DOMAIN Edges : Edges[t] \subseteq s}

\* Each independent decision has a powerset of input facts. Slot facts
\* summarize the entire list (e.g. nonCParam iff some parameter fails).
Fields == [
  cstruct |-> {"annotated","generic","interface","enum","capture","nonCField","unitField","flex"},
  cdecl |-> {"top","generic","foreign","annotated","notFunction"},
  foreign |-> {"body","modifier","missingParam","missingResult","ellipsis","last","badExtra"},
  signature |-> {"nonCParam","unitParam","nonCResult","vaResult","named","default","external"},
  capture |-> {"cLambda","local","outer","receiver","global","nested"},
  call |-> {"unsafeFn","cfunc","block","unsafeBody","asValue"},
  pointer |-> {"add","subtract","read","write","cast","block","unsafeBody"},
  inout |-> {"cfunc","unsafe","var","ctype","cstring","unit","class","indirect","zero"},
  array |-> {"arrayFormal","ptrFormal","arrayActual","sameElem","sameSize","byref"},
  convention |-> {"block","foreign","cfunc","top","explicit","cdecl"},
  iface |-> {"inherit","implement","extend","implicit","ctype"}]
Slots == {"parameter","result","field","pointee","element","vararg"}
Rules == DOMAIN Fields \cup Slots
Inputs(r) == IF r \in Slots THEN {{t} : t \in Universe} ELSE SUBSET Fields[r]
\* Declarative policy. See README.md for the chapter headings and line ranges.
Allowed(r,f) ==
 CASE r \in Slots -> /\ f \subseteq Denotes
                     /\ ("Unit" \in f => r \in {"result","pointee"})
                     /\ ("va" \in f => r # "result")
   [] r = "cstruct" -> /\ "annotated" \in f
                       /\ Cardinality(f) = 1
   [] r = "cdecl" -> /\ "top" \in f /\ "generic" \notin f /\ "notFunction" \notin f
                     /\ ("foreign" \in f \/ "annotated" \in f)
   [] r = "foreign" -> f \subseteq {"ellipsis","last"} /\ ("ellipsis" \in f => "last" \in f)
   [] r = "signature" -> f = {}
   [] r = "capture" -> "cLambda" \notin f \/ f \subseteq {"cLambda","local","global"}
   [] r = "call" -> IF "asValue" \in f THEN "unsafeFn" \notin f
                    ELSE ("unsafeFn" \in f \/ "cfunc" \in f) =>
                         ("block" \in f \/ "unsafeBody" \in f)
   [] r = "pointer" -> f = {} \/ "block" \in f \/ "unsafeBody" \in f
   [] r = "inout" -> f \in {{"cfunc","unsafe","var","ctype"},
                             {"cfunc","unsafe","var","ctype","zero"}}
   [] r = "array" -> /\ {"arrayActual","sameElem","byref"} \subseteq f
                     /\ IF "arrayFormal" \in f
                        THEN "sameSize" \in f /\ "ptrFormal" \notin f
                        ELSE "ptrFormal" \in f
   [] r = "convention" -> "explicit" \notin f \/
       ("cdecl" \in f /\ "top" \in f /\
        ("block" \in f \/ "foreign" \in f \/ "cfunc" \in f))
   [] r = "iface" -> f \subseteq {"implicit","ctype"} /\ ("implicit" \in f => "ctype" \in f)

\* Reference checker, implemented as rejection guards. "array" is the
\* VArray-argument branch only. "iface" tests requested conversions.
Any(f,bad) == f \cap bad # {}
Reject(r,f) ==
 CASE r \in Slots -> ~ (f \subseteq known) \/
                      (IF r = "result" THEN "va" \in f
                       ELSE r # "pointee" /\ "Unit" \in f)
   [] r = "cstruct" -> "annotated" \notin f \/
      Any(f,{"generic","interface","enum","capture","nonCField","unitField","flex"})
   [] r = "cdecl" -> Any(f,{"notFunction","generic"}) \/ "top" \notin f \/
                     ~Any(f,{"foreign","annotated"})
   [] r = "foreign" -> Any(f,{"body","modifier","missingParam","missingResult","badExtra"}) \/
                       ("ellipsis" \in f /\ "last" \notin f)
   [] r = "signature" -> Any(f,{"nonCParam","nonCResult","named","default"}) \/
                         Any(f,{"unitParam","vaResult","external"})
   [] r = "capture" -> Mutation # "allowCapture" /\ "cLambda" \in f /\
                       Any(f,{"outer","receiver","nested"})
   [] r = "call" -> ("unsafeFn" \in f /\ "asValue" \in f) \/
                    (~Any(f,{"block","unsafeBody","asValue"}) /\ Any(f,{"unsafeFn","cfunc"}))
   [] r = "pointer" -> Any(f,{"add","subtract","read","write","cast"}) /\
                       ~Any(f,{"block","unsafeBody"})
   [] r = "inout" -> ~({"cfunc","unsafe","var","ctype"} \subseteq f) \/
                     Any(f,{"cstring","unit","class","indirect"}) \/
                     (Mutation = "banZero" /\ "zero" \in f)
   [] r = "array" -> ("ptrFormal" \in f) = ("arrayFormal" \in f) \/
                     "arrayActual" \notin f \/ "sameElem" \notin f \/ "byref" \notin f \/
                     ("arrayFormal" \in f /\ "sameSize" \notin f)
   [] r = "convention" -> "explicit" \in f /\
       ("cdecl" \notin f \/ "top" \notin f \/ ~Any(f,{"block","foreign","cfunc"}))
   [] r = "iface" -> Any(f,{"inherit","implement","extend"}) \/
                     ("implicit" \in f /\ "ctype" \notin f)

Init == /\ known = Seed /\ phase = "close" /\ rule = "none"
        /\ flags = {} /\ accepted = FALSE /\ live = FALSE
Next ==
  CASE phase = "close" ->
      /\ known' = Grow(known)
      /\ phase' = IF known' = known THEN "choose" ELSE "close"
      /\ UNCHANGED <<rule, flags, accepted, live>>
    [] phase = "choose" ->
      /\ rule' \in Rules /\ flags' \in Inputs(rule')
      /\ phase' = "check" /\ UNCHANGED <<known, accepted, live>>
    [] phase = "check" ->
      /\ accepted' = ~Reject(rule,flags)
      /\ live' = (accepted' /\ rule = "inout")
      /\ phase' = IF live' THEN "during" ELSE "done"
      /\ UNCHANGED <<known,rule,flags>>
    [] phase = "during" ->
      /\ phase' = "done" /\ live' = FALSE
      /\ UNCHANGED <<known,rule,flags,accepted>>
    [] phase = "done" -> UNCHANGED vars

Decided == phase \in {"during","done"}
TypeOK == /\ known \subseteq Universe /\ accepted \in BOOLEAN /\ live \in BOOLEAN
          /\ phase \in {"close","choose","check","during","done"}
          /\ IF phase \in {"close","choose"} THEN rule = "none" /\ flags = {}
             ELSE rule \in Rules /\ flags \in Inputs(rule)
Soundness == /\ known \subseteq Denotes
             /\ (Decided /\ accepted => Allowed(rule,flags))
Completeness == /\ (phase # "close" => Denotes \subseteq known)
                /\ (Decided /\ Allowed(rule,flags) => accepted)
Lifetime == live = (phase = "during" /\ rule = "inout" /\ accepted)
=============================================================================
