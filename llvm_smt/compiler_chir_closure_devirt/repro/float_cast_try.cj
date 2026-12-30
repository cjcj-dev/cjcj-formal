@OverflowWrapping
func castW(x: Float64): Int64 { Int64(x) }
@OverflowSaturating
func castS(x: Float64): Int32 { Int32(x) }
func tw(x: Float64): Int64 { try { castW(x) } catch (e: Exception) { println("caught W"); -7 } }
func ts(x: Float64): Int64 { try { Int64(castS(x)) } catch (e: Exception) { println("caught S"); -7 } }
main(a: Array<String>): Int64 {
  let z = Float64(a.size)
  for (x in [1.0e30 + z, z / z, 1.0 / z, -1.0 / z]) { println(tw(x)); println(ts(x)) }
  return 0
}
