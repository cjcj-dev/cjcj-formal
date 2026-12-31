---- MODULE SemaGenericsCoherence ----
EXTENDS Integers, FiniteSets

CONSTANTS
    Types,
    TVar,
    Ifaces,
    Pkgs,
    LocalPkg

VARIABLES
    extSet,
    flagSet,
    orphSet

vars == <<extSet, flagSet, orphSet>>

TypeOrVar == Types \cup {TVar}

ExtRec == [pkg: Pkgs, tyArg: TypeOrVar,
           iface: Ifaces, ifaceArg: TypeOrVar]

Subst(ty, mapping) ==
    IF ty = TVar THEN mapping ELSE ty

IsOrphanViolation(e) ==
    /\ e.pkg = LocalPkg
    /\ e.tyArg /= TVar
    /\ e.ifaceArg /= TVar

AreDuplicates(e1, e2) ==
    /\ e1 /= e2
    /\ e1.iface = e2.iface
    /\ \E mapping \in TypeOrVar:
        Subst(e2.ifaceArg, mapping) = e1.ifaceArg
    /\ (e1.tyArg /= TVar \/ e2.tyArg /= TVar)

NewDups(e) ==
    {<<e, o>> : o \in {x \in extSet : AreDuplicates(e, x) \/ AreDuplicates(x, e)}}

Init ==
    /\ extSet = {}
    /\ flagSet = {}
    /\ orphSet = {}

AddExtend(e) ==
    /\ e \notin extSet
    /\ Cardinality(extSet) < 3
    /\ extSet' = extSet \cup {e}
    /\ flagSet' = flagSet \cup NewDups(e)
    /\ orphSet' = IF IsOrphanViolation(e)
                  THEN orphSet \cup {e}
                  ELSE orphSet

Next == \E e \in ExtRec: AddExtend(e)

ASSUME SubstCompSound ==
    \A ty \in TypeOrVar :
      \A s1 \in TypeOrVar :
        \A s2 \in TypeOrVar :
          Subst(Subst(ty, s1), s2) = Subst(ty, Subst(s1, s2))

ASSUME SubtypeReflexive == \A t \in Types : t = t

OrphanLocalSafe ==
    \A e \in extSet :
        (e.tyArg = TVar) => (e \notin orphSet)

Spec == Init /\ [][Next]_vars
====
