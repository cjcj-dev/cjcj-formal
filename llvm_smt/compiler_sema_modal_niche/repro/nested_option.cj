class C { var x: Int64 = 0 }
func g<T>(o: Option<T>): String { match (o) { case Some(_) => "S" case None => "N" } }
func gg<T>(o: Option<Option<T>>): String { match (o) { case Some(Some(_)) => "SS" case Some(None) => "SN" case None => "N" } }
func c1(o: ?C): String { match (o) { case Some(_) => "S" case None => "N" } }
func c2(o: ??C): String { match (o) { case Some(Some(_)) => "SS" case Some(None) => "SN" case None => "N" } }
func c3(o: ???C): String { match (o) { case Some(Some(Some(_))) => "SSS" case Some(Some(None)) => "SSN" case Some(None) => "SN" case None => "N" } }
enum E { | N | V(Array<Int64>) }
func e1(o: E): String { match (o) { case V(_) => "V" case N => "N" } }
func e2(o: ?E): String { match (o) { case Some(V(_)) => "SV" case Some(N) => "SN" case None => "N" } }
enum Q { | N0 | P(String) }
func q1(o: Q): String { match (o) { case P(_) => "P" case N0 => "N" } }
enum K { | K0 | K1(Int64, C) | K2(C) }
func k1(o: ?K): String { match (o) { case Some(K0) => "S0" case Some(K1(_, _)) => "S1" case Some(K2(_)) => "S2" case None => "N" } }
main(): Int64 {
    let c = C()
    let n1: ?C = None
    let sn: ??C = Some(n1)
    let n2: ??C = None
    println(c1(Some(c)) + " " + c1(None) + " " + c2(Some(Some(c))) + " " + c2(sn) + " " + c2(n2))
    println(c3(Some(Some(Some(c)))) + " " + c3(Some(Some(None))) + " " + c3(Some(None)) + " " + c3(None))
    println(g<C>(Some(c)) + " " + g<C>(None) + " " + g<?C>(Some(n1)) + " " + g<?C>(None) + " " + gg<C>(Some(Some(c))) + " " + gg<C>(sn) + " " + gg<C>(n2) + " " + gg<?C>(Some(Some(None))) + " " + gg<?C>(Some(None)))
    println(e1(V([])) + " " + e1(V(Array<Int64>())) + " " + e1(N) + " " + e2(Some(V([]))) + " " + e2(Some(N)) + " " + e2(None))
    println(q1(P("")) + " " + q1(P(String())) + " " + q1(N0) + " " + k1(Some(K0)) + " " + k1(Some(K1(1, c))) + " " + k1(Some(K2(c))) + " " + k1(None) + " " + g<K>(Some(K0)) + " " + g<K>(None))
    0
}
