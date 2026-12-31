enum E { Zero | One(Bool) }
func classify(p: (E, Bool), flag: Bool): Int64 {
    match (p) {
        case (Zero, _) | (One(false), _) => 0
        case (One(true), false) => 1
        case (One(true), true) where flag => 2
    }
}
