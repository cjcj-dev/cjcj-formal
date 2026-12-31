main() {
    let (ok, data) = processGcovBody(["-:0:Source:p.cj", "1:1:println(\"@Test\")",
        "#####:2:work() // @Test", "1:3:if (ok) {}", "branch 0 taken 9223372036854775808",
        "branch -1 taken 1", "branch 1 taken bad"])
    println("parsed=${ok} noncode=${data.noncode} branches=${data.branches[3][0]},${data.branches[3][-1]},${data.branches[3][1]}")
    let (_, first) = processGcovBody(["-:0:Source:p.cj", "0:1:work()", "branch 0 taken 0", "0:2:skip()"])
    let (_, second) = processGcovBody(["-:0:Source:p.cj", "1:1:work()", "branch 0 taken 3", "branch 1 never executed"])
    let merged = CoverageData("p.cj", mergeGcovData(ArrayList<GcovData>([first,second])))
    let (lines, hits, _) = merged.coverage()
    let (branches, taken, _) = merged.coverage(showBranch: true)
    println("merged=${hits}/${lines},${taken}/${branches}")
    let image = ElfImage("stub.elf")
    image.symbols.add(ElfSymbol(100,50,"outer"))
    image.symbols.add(ElfSymbol(110,5,"inner"))
    println("overlap=[${image.symbol(120)}]")
    let profile = Profile()
    profile.strings[1] = "loop"
    profile.frames[1] = StackFrame(1,0,0)
    let stack = StackTrace(0)
    stack.frames.add(1)
    stack.frames.add(1)
    profile.traces[1] = stack
    let counts = HashMap<UInt64,UInt64>()
    counts[1] = 1
    profile.samples[1] = counts
    SampleReport(profile).flat()
    stack.frames.remove(at: 1)
    SampleReport(profile).flat()
    profile.strings[2] = "caller"
    profile.frames[2] = StackFrame(2,0,0)
    stack.frames.add(2)
    SampleReport(profile).flat()
    profile.frames[1] = StackFrame(99,0,0)
    println("missing-name=[${SampleReport(profile).stacks[0].names[0]}]")
    let r = SymbolResolver()
    r.maps.add(ProcessMap(10,20,10,"/A",None))
    println(r.resolve(12))
    r.maps.clear()
    r.maps.add(ProcessMap(10,20,10,"/B",None))
    println(r.resolve(12))
}
