var shouldBreak = true
func maybe(): Bool { shouldBreak }
func verify(): Unit {}
func verify(x: Int64): Unit { @Assert(x == 1) }
func assertTrue(x: String): Unit { println(x) }
@Test
class Suite {
  @TestCase
  func dormant(): Unit { let f = { => @Assert(true) } }
  @TestCase
  func deadSleep(): Unit {
    func never(): Unit { sleep(Duration.second) }
    @Assert(true)
  }
  @TestCase
  func breaks(): Unit {
    for (i in 0..1) {
      if (maybe()) { break }
      @Assert(i == 0)
    }
  }
  @TestCase
  func siblings(): Unit {
    func inner(): Unit { @Assert(true) }
    func outer(): Unit { inner() }
    outer()
  }
  @TestCase
  func emptyOverload(): Unit { verify() }
  @TestCase
  func checkedOverload(): Unit { verify(1) }
  @TestCase
  func shadow(): Unit { assertTrue("just logging") }
  @TestCase
  func noAssert(): Unit { println("a") }
}

func firstStep(): Unit { lastStep() }
func lastStep(): Unit { @Assert(true) }
@Test
func transitive(): Unit { firstStep() }
@Test
func sleepy(): Unit {
    sleep(Duration.second)
    @Assert(true)
}
