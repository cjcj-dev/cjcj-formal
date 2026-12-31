func f(p: (Bool, Bool), b: Bool): Int64 {
    let x: Int64
    match (p) {
        case (_, _) where (if (b) { x = 1; true } else { x = 2; false }) => x
        case _ => x
    }
}
