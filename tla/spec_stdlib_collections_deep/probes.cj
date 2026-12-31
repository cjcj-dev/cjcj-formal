package probes
import std.collection.ConcurrentModificationException

// std.core's package-restricted array primitives are unavailable to this package.
extend<T> Array<T> {
    unsafe func probeRead(i: Int64): T { this[i] }
    unsafe func probeWrite(i: Int64, v: T): Unit { this[i] = v }
}

private struct Key <: Hashable & Equatable<Key> {
    Key(let id: Int64) {}
    public func hashCode(): Int64 { 7 }
    public operator func ==(other: Key): Bool { id == other.id }
    public operator func !=(other: Key): Bool { id != other.id }
}

func require(ok: Bool): Unit {
    if (!ok) { throw IllegalStateException("source/model mismatch") }
}

// Obtain the root through a successful search, without exposing private data.
// Check occupancy, ordering intervals, parent pointers and equal leaf depth.
func inspect(n: Node<Int64, Int64>, lo: Int64, hi: Int64): (Int64, Int64) {
    require(n.entrySize >= (if (n._parent.isNone()) { 1 } else { 5 }) && n.entrySize <= 11)
    require(n.isLeaf() || n.childrenSize == n.entrySize + 1)
    var lower = lo
    var count = n.entrySize
    var height = 0
    for (i in 0..(n.entrySize+1)) {
        let upper = if (i < n.entrySize) { n.entries[i].key } else { hi }
        require(lower < upper && upper <= hi)
        if (!n.isLeaf()) {
            let c = n.children[i]
            require(refEq(n, c._parent.getOrThrow()))
            let (sz,h) = inspect(c,lower,upper)
            require(i == 0 || height == h+1)
            height = h+1
            count += sz
        }
        lower = upper
    }
    return (count,height)
}

func balance(m: TreeMap<Int64,Int64>): Unit {
    if (!m.isEmpty()) {
        var node = m.getFirstEntry().replaceNode.getOrThrow()
        while (let Some(parent) <- node._parent) { node = parent }
        require(inspect(node,-1,288)[0] == m.size)
    }
}

func trees(): Unit {
    for (n in [10, 11, 17]) {
        let m = TreeMap<Int64, Int64>()
        let s = TreeSet<Int64>()
        for (i in 0..n) { m.add(i,i); s.add(i) }
        let it = m.iterator()
        let back = s.backward(8)
        require(m.add(n-1, 99) == Some(n-1) && !s.add(n-1))
        try { it.next() } catch (_: ConcurrentModificationException) { println("map-cme-${n}") }
        try { back.next() } catch (_: ConcurrentModificationException) { println("set-cme-${n}") }
    }
    let t = TreeMap<Int64, Int64>()
    for (i in 0..12) { t.add(i,i) }
    println("reduce=${t.reduce({a,_ => a}).getOrThrow()}")
    let same = TreeSet<Int64>(5,{i => i})
    try { same.remove(all: same) } catch (_: ConcurrentModificationException) {
        println("self-remove=${same.size}")
    }
    let cursor = t.forward(4)
    t.remove(6)
    var stale = false
    try { cursor.next() } catch (_: ConcurrentModificationException) { stale = true }
    require(stale)
    for (mode in 0..3) {
        let m = TreeMap<Int64, Int64>()
        let s = TreeSet<Int64>()
        for (i in 0..144) {
            let k = 2 * (if (mode == 1) { 143-i } else { i })
            require(m.add(k, k+1).isNone() && s.add(k))
            balance(m)
        }
        for (mark in -1..290) {
            for (inc in [true,false]) {
                let a = m.forward(mark,inclusive:inc)
                let b = s.backward(mark,inclusive:inc)
                for (i in 0..144) {
                    let k = 2*i
                    if (k > mark || (inc && k == mark)) { require(a.next().getOrThrow()[0] == k) }
                    let r = 286-k
                    if (r < mark || (inc && r == mark)) { require(b.next() == Some(r)) }
                }
                require(a.next().isNone() && b.next().isNone())
            }
        }
        for (i in 0..144) {
            let key = 2 * (if (mode == 0) { i } else if (mode == 1) { 143-i } else { i*37%144 })
            require(m.remove(key) == Some(key+1) && s.remove(key))
            balance(m)
            let keys = s.iterator()
            var last = -1
            for ((k,v) in m) {
                require(k > last && k != key && v == k+1 && keys.next() == Some(k))
                last = k
            }
            require(keys.next().isNone() && m.size == 143-i && s.size == m.size)
        }
    }
}

func lists(): Unit {
    let a = ArrayList<Int64>(16)
    a.add(all: [1,2,3])
    require(a.clone().capacity == 3 && a.slice(1..=2).size == 2)
    try {
        a.slice(Range<Int64>(-1, 2, 1, false, true, false))
    } catch (_: IndexOutOfBoundsException) { println("absent-start") }
    try {
        a.remove(-1..-1)
        println("negative-empty")
    } catch (_: IndexOutOfBoundsException) {}
    try {
        a.remove(0..=Int64.Max)
    } catch (_: OverflowException) { println("closed-overflow") }
      catch (_: IndexOutOfBoundsException) {}
    let omitted = a.clone()
    try {
        omitted.remove(Range<Int64>(0, Int64.Max, 1, true, false, true))
    } catch (_: OverflowException) { println("omitted-overflow") }
    let it = a.iterator()
    try {
        a.removeIf { v =>
            if (v == 3) { throw IllegalStateException("stop") }
            v == 1
        }
    } catch (_: IllegalStateException) {
        println("partial=${a[0]},${a[1]},${a[2]}")
        try { println("iterator=${it.next().getOrThrow()}") } catch (_: ConcurrentModificationException) {}
    }
    let d = ArrayDeque<Int64>()
    d.reserve(8)
    let cap = d.capacity
    for (i in 0..8) { d.addFirst(i) }
    println("reserve=${cap}->${d.capacity}")
    for (i in 0..8) { require(d.removeLast() == Some(i)) }
    let l = LinkedList<Int64>()
    let b = l.addLast(2)
    l.addBefore(b, 1)
    l.addAfter(b, 3)
    let r = l.splitOff(b)
    require(l.last == Some(1) && r.first == Some(2) && r.size == 2)
    r.reverse()
    require(r.remove(b) == 2 && r.last == Some(3))
}

func maps(): Unit {
    let a = Key(1)
    let b = Key(2)
    let m = ConcurrentHashMap<Key, Int64>(128)
    m.add(a,1)
    m.replace(a, { v: Int64 => m.add(b,2); v+1 })
    println("replace=${m.contains(b)},${m.size}")
    let n = ConcurrentHashMap<Key, Int64>(128)
    n.add(a,1)
    n.remove(a, { _: Int64 => n.add(b,2); true })
    println("remove=${n.contains(b)},${n.size}")
    let g = ConcurrentHashMap<Key, Int64>(16)
    let calls = [0]
    g.entryView(a) { view =>
        calls[0]++
        for (i in 2..70) { g.add(Key(i),i) }
        view.value = 1
    }
    require(calls[0] == 1 && g.size == 69)
    for (i in 1..70) { require(g.get(Key(i)) == Some(i)) }
    g.entryView(a) { _ => g.remove(a) }
    require(g.get(a) == Some(1) && g.size == 69)
}
main() {
    trees()
    lists()
    maps()
    println("source-ok")
}
