    @TestCase
    func formalSplitPartition(): Unit {
        for (n in [63, 64, 65, 96]) {
            for (padding in [0, 32]) {
                for (jobs in [1u64, 2u64, 4u64]) {
                    let parts = Fixture(n, padding).Split(jobs)
                    let names = HashSet<String>()
                    for (part in parts) {
                        for (fn in part.chirFuncs) { @Assert(names.add(fn.GetIdentifierWithoutPrefix())) }
                    }
                    @Assert(names.size, n)
                    let cap: Int64 = if (padding == 0 || n < 64) { 1 } else if (n == 96) { 3 } else { 2 }
                    @Assert(parts.size, min(cap, Int64(jobs)))
                }
            }
        }
    }
