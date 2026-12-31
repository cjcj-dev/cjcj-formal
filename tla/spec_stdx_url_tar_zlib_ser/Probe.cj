// Compiled with private copies of the four packages in the runner's scratch directory.
package check
import std.io.*

func requireCheck(b: Bool, msg: String) {
    if (!b) { throw Exception(msg) }
}

func header(flag: Byte, size: Int64): Array<Byte> {
    let h = TarHeaderBuffer()
    "item".encodeTo(h[FieldLocation.NAME])
    "dir".encodeTo(h[FieldLocation.PREFIX])
    size.encodeOcatalTo(h[FieldLocation.SIZE])
    h[FieldLocation.TYPE_FLAG][0] = flag
    USTAR_MAGIC.encodeTo(h[FieldLocation.MAGIC])
    USTAR_VERSION.encodeTo(h[FieldLocation.VERSION])
    let out = ByteBuffer()
    h.writeTo(out)
    let raw = Array<Byte>(512, repeat: 0)
    readExactly(out, raw)
    return raw
}

func checkTar() {
    let bytes = header(b'0', 513)
    let h = TarHeader.tryReadHeader(TarHeaderBuffer(bytes)).getOrThrow()
    requireCheck(h.name == "dir/item" && h.size == 513, "ustar fields")
    bytes[0] = b'j'
    try {
        TarHeader.tryReadHeader(TarHeaderBuffer(bytes))
        throw Exception("wrong checksum accepted")
    } catch (_: TarException) {}
    let data = ByteBuffer()
    let record = "15 path=second\n".toArray()
    data.write(header(b'x', record.size))
    data.write(record)
    data.write(Array<Byte>(512 - record.size, repeat: 0))
    data.write(header(b'0', 0))
    data.write(header(b'0', 0))
    data.write(Array<Byte>(1024, repeat: 0))
    let reader = TarReader(data)
    requireCheck(reader.tryGetNextEntry().getOrThrow().name == "second", "PAX path")
    requireCheck(reader.tryGetNextEntry().getOrThrow().name == "dir/item", "PAX lifetime")
    requireCheck(reader.tryGetNextEntry().isNone(), "end block")
}

func checkStreams() {
    let buf = ByteBuffer()
    let enc = CompressOutputStream(buf, bufLen: 2)
    enc.write("abc".toArray())
    enc.flush()
    enc.flush()
    enc.write("def".toArray())
    enc.close()
    enc.close()
    try {
        enc.flush()
        throw Exception("flush after close")
    } catch (_: ZlibException) {}
    let sink = ByteBuffer()
    let dec = DecompressOutputStream(sink, bufLen: 2)
    let chunk = Array<Byte>(1, repeat: 0)
    while (buf.read(chunk) > 0) {
        dec.write(chunk)
        dec.flush()
    }
    dec.close()
    dec.close()
    let plain = Array<Byte>(6, repeat: 0)
    readExactly(sink, plain)
    requireCheck(String.fromUtf8(plain) == "abcdef" && sink.read(chunk) == 0, "stream data")
    try {
        DecompressOutputStream(ByteBuffer()).close()
        throw Exception("empty inflate")
    } catch (_: ZlibException) {}
}

main() {
    let u = URL.parse("HTTP://H/a//b/../%2F?#")
    requireCheck(u.toString() == "http://h/a//%2F?#" && u.path == "/a///", "URL")
    let s = "a%/ ?中"
    requireCheck(URL.decodeComponent(URL.encodeComponent(s)) == s, "component")
    try {
        URL.parse("http://h/%GG")
        throw Exception("bad escape")
    } catch (_: UrlSyntaxException) {}
    try {
        if (URL.parse("http://h/%GG/../a").toString() == "http://h/a") { println("erased") }
    } catch (_: UrlSyntaxException) {}
    if (URL.parse("x:/a").toString() == "x:///a") { println("authority") }
    let x: Option<Option<Int64>> = Some(Option<Int64>.None)
    if (Option<Option<Int64>>.deserialize(x.serialize()).isNone()) { println("nested") }
    let a = [Int64.Min, 0, Int64.Max]
    let b = Array<Int64>.deserialize(a.serialize())
    requireCheck(b == a, "array")
    let obj = DataModelStruct()
    for (i in 0..10) { obj.add(field(i.toString(), i)) }
    obj.add(field("8", 23))
    requireCheck(Int64.deserialize(obj.get("8")) == 23 && obj.getFields().size == 10, "index")
    checkTar()
    checkStreams()
    println("ok")
}
