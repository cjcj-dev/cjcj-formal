------------------------- MODULE BigIntDecimalOps -------------------------
EXTENDS Integers

\* Decimal (x,s) means x * 10^(-s). Align both operands before division.
\* In reScale, the divisor is exactly one unit of the requested scale t.
CONSTANTS IntBound, DecimalBound, RescaleBound, ScaleBound
Scales == (-ScaleBound)..ScaleBound
Modes == {"Up", "Down", "Ceiling", "Floor", "HalfUp", "HalfEven"}
Abs(z) == IF z < 0 THEN -z ELSE z
Sign(z) == IF z < 0 THEN -1 ELSE IF z > 0 THEN 1 ELSE 0
Max(i,j) == IF i > j THEN i ELSE j

\* big_int.cj:648-699,1944-2005. Magnitudes abstract the limb routines.
Add(u,v) ==
    IF Sign(u) = Sign(v) THEN Sign(u) * (Abs(u) + Abs(v))
    ELSE IF Abs(u) >= Abs(v) THEN Sign(u) * (Abs(u) - Abs(v))
    ELSE Sign(v) * (Abs(v) - Abs(u))
Mul(u,v) == Sign(u) * Sign(v) * Abs(u) * Abs(v)

VARIABLES kind, x, y, s, t, pc, a, b, scale, sum, diff, prod, ps,
          q, r, eq, er, mode, result
inputs == <<kind, x, y, s, t>>
arithmetic == <<a, b, scale, sum, diff, prod, ps>>
division == <<q, r, eq, er>>
vars == <<inputs, pc, arithmetic, division, mode, result>>

Inputs ==
    \/ /\ kind = "BigInt" /\ s = 0 /\ t = 0
       /\ x \in (-IntBound)..IntBound /\ y \in (-IntBound)..IntBound
    \/ /\ kind = "Decimal" /\ s \in Scales /\ t \in Scales
       /\ x \in (-DecimalBound)..DecimalBound /\ y \in (-DecimalBound)..DecimalBound
    \/ /\ kind = "reScale" /\ s \in Scales /\ t \in Scales
       /\ x \in (-RescaleBound)..RescaleBound /\ y = 1

Init ==
    /\ Inputs /\ pc = "start"
    /\ a = 0 /\ b = 0 /\ scale = 0 /\ sum = 0 /\ diff = 0
    /\ prod = 0 /\ ps = 0 /\ q = 0 /\ r = 0 /\ eq = 0 /\ er = 0
    /\ mode = "none" /\ result = 0

\* decimal.cj:610-703. Addition raises the smaller scale. Multiplication
\* operates on the original coefficients, adding the original scales.
Align ==
    /\ pc = "start" /\ pc' = "aligned"
    /\ scale' = Max(s,t)
    /\ a' = x * 10^(scale' - s) /\ b' = y * 10^(scale' - t)
    /\ sum' = Add(a',b') /\ diff' = Add(a',-b')
    /\ prod' = Mul(x,y) /\ ps' = s + t
    /\ UNCHANGED <<inputs, division, mode, result>>

Divide ==
    /\ pc = "aligned"
    /\ IF b = 0
       THEN /\ pc' = "ArithmeticException" /\ UNCHANGED division
       ELSE /\ pc' = "divided"
            /\ q' = Sign(a) * Sign(b) * (Abs(a) \div Abs(b))
            /\ r' = Sign(a) * (Abs(a) % Abs(b))
            \* big_int.cj:810-818. Only the old Euclidean API adjusts.
            /\ eq' = IF r' < 0 THEN q' - Sign(b) ELSE q'
            /\ er' = IF r' < 0 THEN r' + Abs(b) ELSE r'
    /\ UNCHANGED <<inputs, arithmetic, mode, result>>

\* decimal.cj:1873-1902,2193-2202. Sign comes from operands even at q=0.
direction == Sign(a) * Sign(b)
Carry(m) ==
    /\ r # 0
    /\ CASE m = "Up" -> TRUE
         [] m = "Down" -> FALSE
         [] m = "Ceiling" -> direction > 0
         [] m = "Floor" -> direction < 0
         [] m = "HalfUp" -> 2 * Abs(r) >= Abs(b)
         [] m = "HalfEven" -> (2 * Abs(r) > Abs(b) \/
                                (2 * Abs(r) = Abs(b) /\ Abs(q) % 2 = 1))

Round ==
    /\ pc = "divided" /\ pc' = "done"
    /\ mode' \in Modes
    /\ result' = IF Carry(mode') THEN q + direction ELSE q
    /\ UNCHANGED <<inputs, arithmetic, division>>

Finished == pc \in {"done", "ArithmeticException"}
Step == Align \/ Divide \/ Round
Next == Step \/ (Finished /\ UNCHANGED vars)
Spec == Init /\ [][Next]_vars /\ WF_vars(Step)
Terminates == <>Finished

TypeOK ==
    /\ Inputs /\ pc \in {"start", "aligned", "divided", "done", "ArithmeticException"}
    /\ scale \in Scales /\ ps \in (-(2*ScaleBound))..(2*ScaleBound)
    /\ {a,b,sum,diff,prod,q,r,eq,er,result} \subseteq Int
    /\ IF pc = "done" THEN mode \in Modes ELSE mode = "none"

\* Independent integer reference in units of the smallest modeled quantum.
Units(z,k) == z * 10^(ScaleBound - k)
Algebra ==
    pc # "start" =>
      /\ scale >= s /\ scale >= t /\ scale \in {s,t}
      /\ Units(a,scale) = Units(x,s) /\ Units(b,scale) = Units(y,t)
      /\ Units(sum,scale) = Units(x,s) + Units(y,t)
      /\ Units(diff,scale) = Units(x,s) - Units(y,t)
      /\ ps = s + t /\ prod * 10^(2*ScaleBound - ps) = Units(x,s) * Units(y,t)
      /\ Add(diff,b) = a /\ Add(sum,-b) = a

ZeroGuard ==
    pc \in {"divided","done","ArithmeticException"} =>
      /\ (pc = "ArithmeticException") = (y = 0)
      /\ (y = 0 => division = <<0,0,0,0>>)

DivisionLaws ==
    pc \in {"divided","done"} =>
      /\ Units(x,s) = q * Units(y,t) + Units(r,scale)
      /\ Abs(r) < Abs(b) /\ (r = 0 \/ Sign(r) = Sign(x))
      /\ (q = 0 \/ Sign(q) = Sign(x) * Sign(y))
      /\ a = eq * b + er /\ 0 <= er /\ er < Abs(b)

\* Measure error directly, without recomputing Carry or using q's parity.
RoundingLaws ==
    pc = "done" =>
      LET err == (result * b - a) * Sign(b)
          d == Abs(b)
      IN /\ Abs(err) < d
         /\ (r = 0 => err = 0)
         /\ (mode = "Up" => Abs(result * b) >= Abs(a))
         /\ (mode = "Down" => Abs(result * b) <= Abs(a))
         /\ (mode = "Ceiling" => err >= 0)
         /\ (mode = "Floor" => err <= 0)
         /\ (mode \in {"HalfUp","HalfEven"} => 2 * Abs(err) <= d)
         /\ (mode = "HalfUp" /\ 2 * Abs(err) = d => Abs(result * b) > Abs(a))
         /\ (mode = "HalfEven" /\ 2 * Abs(err) = d => Abs(result) % 2 = 0)
         /\ (kind = "reScale" /\ t >= s => Units(result,t) = Units(x,s))
=============================================================================
