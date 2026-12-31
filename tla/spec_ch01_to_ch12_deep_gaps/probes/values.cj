func classify(t: (Int64, (Bool, Int64))): Int64 {
    match (t) {
        case (1, (true, n)) => n
        case (_, (false, n)) => -n
        case _ => 0
    }
}
main() {
    var xs: VArray<Int64, $2> = [1, 2]
    let saved = xs
    xs[0] = 3
    println(saved[0])
    println(xs[0])
    for (a in [1, 2]) {
        for (b in [false, true]) {
            for (c in [3, 4]) {
                let t = (a, (b, c))
                println(t == (1, (true, 3)))
                println(t != (1, (true, 3)))
                println(classify(t))
            }
        }
    }
}
