var globalCell = Cell()
struct Cell {
    var n: Int64
    init() { n = 0 }
    const init(k: Int64) {
        this.n = k
        this.n = globalCell.n
    }
}
