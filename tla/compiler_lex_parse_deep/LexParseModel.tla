--------------------------- MODULE LexParseModel ---------------------------
EXTENDS Integers, Sequences

CONSTANT Budget
VARIABLES pc, n, stack, depth, hashes, count, nl, op, radix, part
vars == <<pc, n, stack, depth, hashes, count, nl, op, radix, part>>
Move(q, i, s, d, h, c, b, p) ==
    /\ pc' = q /\ n' = i /\ stack' = s /\ depth' = d
    /\ hashes' = h /\ count' = c /\ nl' = b /\ op' = p

Go(q,i,s,d,h,c,b,p) ==
    /\ Move(q,i,s,d,h,c,b,p) /\ radix' = 0 /\ part' = "off"
Num(k,r,f) ==
    /\ k <= n /\ Move("number",n-k,<<>>,0,0,count,FALSE,-1)
    /\ radix' = r /\ part' = f

Init == /\ pc = "scan" /\ n = Budget /\ stack = <<>> /\ depth = 0
        /\ hashes = 0 /\ count = 0 /\ nl = FALSE /\ op = -1 /\ radix = 0 /\ part = "off"
Top(s) == IF Len(s) = 0 THEN "root" ELSE s[Len(s)]
Pop(s) == SubSeq(s, 1, Len(s)-1)
Code == {"root", "hole", "brace"}
Quotes == {"str", "multi", "J"}
Width(f) == CASE f = "multi" -> 3 [] f = "J" -> 2 [] OTHER -> 1
Emit(s) == IF Len(s) = 0 THEN 1 ELSE 0

\* Byte budget. We forget spellings, retaining a count of parser-visible
\* tokens. Comments and nested string parts never emit independently.
Read(k,s,d,h,e) ==
    /\ k <= n /\ Go("scan", n-k, s, d, h, count+e, FALSE, -1)
Scan ==
    /\ pc = "scan" /\ n > 0
    /\ LET t == Top(stack) IN
       IF depth > 0 THEN
           \/ Read(1,stack,depth,0,0)
           \/ Read(2,stack,depth+1,0,0)
           \/ Read(2,stack,depth-1,0,0)
       ELSE IF hashes > 0 THEN
           \/ Read(1,stack,0,hashes,0)   \* includes short hash runs
           \/ Read(hashes+1,stack,0,0,Emit(stack))
       ELSE IF t \in Code THEN
           \/ \E k \in 1..4 : Read(k,stack,0,0,Emit(stack))
           \/ /\ t = "root"
              /\ \/ Num(1,10,"int")
                 \/ Num(1,10,"dot")
                 \/ \E r \in {2,8,16} : Num(2,r,"prefix")
           \/ Read(2,stack,1,0,0)
           \/ \E h \in 1..2 : Read(h+1,stack,0,h,0)
           \/ \E f \in Quotes : Read(Width(f),Append(stack,f),0,0,0)
           \/ /\ t # "root"
              /\ \/ Read(1,Append(stack,"brace"),0,0,0)
                 \/ Read(1,Pop(stack),0,0,0)
       ELSE
           \/ Read(1,stack,0,0,0)
           \/ Read(2,stack,0,0,0)   \* escape
           \/ /\ t # "J" /\ Read(2,Append(stack,"hole"),0,0,0)
           \/ Read(IF t = "multi" THEN 3 ELSE 1,Pop(stack),0,0,Emit(Pop(stack)))

\* Spelling classes. A digit is valid in radix (decimal in the exponent).
\* Underscores loop only after the first digit. Exponent marker stands for
\* e/E in decimal, p/P in hex. Suffix transitions include the width digits.
\* Stop also models returning a diagnosed incomplete token at EOF or before
\* a non-digit. Parser token counts do not distinguish success from error.
Number ==
    /\ pc = "number"
    /\ \/ Go("scan",n,<<>>,0,0,count+1,FALSE,-1)
       \/ /\ part \in {"int","prefix"} /\ Num(1,radix,"int")
       \/ /\ radix \in {10,16} /\ part \in {"int","prefix"} /\ Num(1,radix,"dot")
       \/ /\ part \in {"dot","fraction"} /\ Num(1,radix,"fraction")
       \/ /\ radix \in {10,16} /\ part \in {"int","fraction"} /\ Num(1,radix,"exp")
       \/ /\ part = "exp" /\ Num(1,radix,"minus")
       \/ /\ part \in {"exp","minus","power"} /\ Num(1,radix,"power")
       \/ /\ part = "int" /\ \E k \in {2,3} : Num(k,radix,"integerSuffix")
       \/ /\ radix = 10 /\ part \in {"fraction","power"} /\ Num(3,radix,"floatSuffix")

\* EOF returns through all scanner frames. Collapse unterminated literals
\* to one error token. No synthetic NL is injected at EOF.
Finish ==
    /\ pc = "scan" /\ n = 0
    /\ Go("parse", count + (IF stack # <<>> \/ hashes > 0 THEN 1 ELSE 0),
          <<>>,0,0,0,FALSE,-1)

\* Precedence representatives: assignment, ?, ??, LT, +/-, **.
\* n is now token fuel. A regular binary step includes its right atom.
\* Non-associative ties diagnose then reduce. The artificial initial DOT
\* is represented by the empty stack (assignment is allowed here).
Ranks == {0,1,2,10,14,16}
Right == {2,16}
Parse ==
    /\ pc = "parse"
    /\ IF n = 0 THEN Go("done",0,<<>>,0,0,0,FALSE,-1)
       ELSE
           \/ Go("parse",n-1,stack,0,0,0,TRUE,-1)   \* newline
           \/ Go("parse",n-1,<<>>,0,0,0,FALSE,-1)   \* semicolon
           \/ Go("parse",n-1,stack,0,0,0,FALSE,-1)  \* atom
           \/ Go("recover",n-1,<<>>,0,0,0,FALSE,-1)
           \/ Go("trial",n-1,stack,0,0,n,nl,-1)  \* checkpoint at LT
           \/ /\ n >= 2
              /\ \E p \in Ranks, prefix \in BOOLEAN :
                    /\ prefix => p \in {1,14}
                    /\ IF nl /\ prefix THEN Go("parse",n-2,<<>>,0,0,0,FALSE,-1)
                       ELSE Go("bind",n-2,stack,0,0,0,FALSE,p)

\* Type parser result abstracted. A successful GT includes the diagnosed
\* <> case. On failure restore the checkpoint then dispatch LT exactly once.
Trial ==
    /\ pc = "trial"
    /\ \/ /\ n > 0
          /\ \/ Go("trial",n-1,stack,0,0,count,nl,-1)
             \/ Go("parse",n-1,stack,0,0,0,FALSE,-1)
       \/ Go("bind",count-1,stack,0,0,0,FALSE,10)
Bind ==
    /\ pc = "bind"
    /\ IF Len(stack) = 0 THEN Go("parse",n,<<op>>,0,0,0,FALSE,-1)
       ELSE IF Top(stack) < op \/ (Top(stack) = op /\ op \in Right)
            THEN Go("parse",n,Append(stack,op),0,0,0,FALSE,-1)
            ELSE Go("bind",n,Pop(stack),0,0,0,FALSE,op)

\* SkipPairedBrackets summarized by nesting depth. A retained target
\* returns to the caller. A newline target is always consumed.
Recover ==
    /\ pc = "recover"
    /\ IF n = 0 THEN
            IF depth > 0 THEN Go("recover",0,<<>>,depth-1,0,0,FALSE,-1)
            ELSE Go("parse",0,<<>>,0,0,0,FALSE,-1)
       ELSE
           \/ Go("recover",n-1,<<>>,depth,0,0,FALSE,-1)
           \/ Go("recover",n-1,<<>>,depth+1,0,0,FALSE,-1)
           \/ /\ depth > 0 /\ Go("recover",n-1,<<>>,depth-1,0,0,FALSE,-1)
           \/ /\ depth = 0
              /\ \/ Go("parse",n,<<>>,0,0,0,FALSE,-1)
                 \/ Go("parse",n-1,<<>>,0,0,0,TRUE,-1)
                 \/ Go("parse",n-1,<<>>,0,0,0,FALSE,-1)

Step == Scan \/ Number \/ Finish \/ Parse \/ Trial \/ Bind \/ Recover
Next == Step \/ (pc = "done" /\ UNCHANGED vars)
Spec == Init /\ [][Next]_vars /\ WF_vars(Step)
Termination == <>(pc = "done")

Bounds ==
    /\ pc \in {"scan","number","parse","bind","trial","recover","done"}
    /\ n \in 0..Budget /\ count \in 0..Budget /\ depth \in 0..Budget
    /\ hashes \in 0..2 /\ nl \in BOOLEAN /\ Len(stack) <= Budget
    /\ IF pc = "bind" THEN op \in Ranks ELSE op = -1
    /\ pc = "trial" => n < count
    /\ pc = "done" => n = 0 /\ stack = <<>> /\ depth = 0
NumberRules ==
    IF pc # "number" THEN radix = 0 /\ part = "off"
    ELSE /\ n + count < Budget /\ stack = <<>>
         /\ radix \in {2,8,10,16}
         /\ part \in {"prefix","int","dot","fraction","exp","minus","power",
                       "integerSuffix","floatSuffix"}
         /\ part = "prefix" => radix # 10
         /\ part = "floatSuffix" => radix = 10
         /\ radix \in {2,8} => part \in {"prefix","int","integerSuffix"}
Fence == [][(pc = "scan" /\ hashes > 0 /\ pc' = "scan" /\ hashes' = 0)
             => n - n' = hashes + 1]_vars
Discipline ==
    IF pc = "scan" THEN
       /\ n + count + Len(stack) + 2*depth + hashes <= Budget
       /\ depth * hashes = 0
       /\ depth + hashes > 0 => Top(stack) \in Code
       /\ \A i \in 1..Len(stack) :
             LET f == stack[i]
                 parent == IF i = 1 THEN "root" ELSE stack[i-1]
             IN CASE f = "hole" -> parent \in {"str","multi"}
                  [] f = "brace" -> parent \in {"hole","brace"}
                  [] OTHER -> f \in Quotes /\ parent \in Code
    ELSE
       /\ hashes = 0 /\ n + depth + Len(stack) <= Budget
       /\ \A i \in 1..Len(stack) : stack[i] \in Ranks
       /\ \A i \in 2..Len(stack) :
            stack[i-1] < stack[i] \/ (stack[i-1] = stack[i] /\ stack[i] \in Right)

\* Lexicographic descent encoded in base Budget+1. Trials charge the saved
\* budget until they commit or hand LT back to the expression parser.
Rank == LET fuel == IF pc = "trial" THEN count ELSE n
            stage == CASE pc = "number" -> 5 [] pc = "scan" -> 4 [] pc \in {"recover","bind"} -> 4
                       [] pc = "parse" -> 3 [] pc = "trial" -> 2 [] OTHER -> 0
            sub == IF pc = "trial" THEN n ELSE Len(stack) + depth
        IN ((IF pc \in {"number","scan"} THEN 6*(Budget+1) ELSE 0) + 6*fuel + stage)*(Budget+1) + sub
Progress == [][Rank' < Rank]_vars
=============================================================================
