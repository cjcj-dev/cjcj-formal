#!/usr/bin/env python3
"""Unified runner for stdx HTTP/1.1 & WebSocket formal verification & audit.

Usage:
    python3 run_stdx_http1_ws_deep.py [--stdx /path/to/stdx] [--require-tlc]
    STDX_ROOT=/path/to/stdx python3 run_stdx_http1_ws_deep.py
"""
import argparse
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import time

sys.dont_write_bytecode = True
from bfs_http1_ws import check_model
from check_http1_ws_smt import main as check_smt

HERE = Path(__file__).resolve().parent
MODEL = "Http1WsProtocol"
DEFAULT_STDX_ROOT = "repos/cjcj-stdx"


def verify_anchors(root: Path):
    manifest = json.loads((HERE / "anchors.json").read_text())
    assert manifest["suite"] == "tla/stdx_http1_ws_deep"
    files = {}
    total_symbols = 0
    for entry in manifest["anchors"]:
        assert entry["repo"] == "stdx" and entry["symbols"]
        path = root / entry["file"]
        source = path.read_text()
        code = re.sub(r"/\*.*?\*/|//[^\n]*", "", source, flags=re.S)
        identifiers = set(re.findall(r"\b[A-Za-z_]\w*\b", code))
        missing = set(entry["symbols"]) - identifiers
        if missing:
            raise AssertionError(f"{path} missing symbols: {sorted(missing)}")
        files[path.name] = source
        total_symbols += len(entry["symbols"])
    assert "const READ_CHUNK_SIZE = 4096" in files["constants.cj"]
    assert "const WRITE_CHUNK_SIZE = 4096" in files["constants.cj"]
    assert "const DEFAULT_MAX_HEADER_COUNT = 100" in files["constants.cj"]
    assert "const MAX_LINE_SIZE = 32 * 1024" in files["constants.cj"]
    print(f"[PASS] stdx anchors: {len(files)} files, {total_symbols} symbols verified against {root}")
    return files, len(files), total_symbols


def report_findings(files):
    """Report live production bugs as non-blocking [FIND] with exact file:line."""
    found = []

    def note(file_name, pattern, description):
        source = files[file_name]
        match = re.search(pattern, source, flags=re.S)
        if match:
            line = source.count("\n", 0, match.start("site")) + 1
            msg = f"[FIND] src/stdx/net/http/{file_name}:{line} {description}"
            found.append(msg)
            print(msg)

    # 1. WebSocket client Upgrade vacuous-truth bypass
    note(
        "websocket.cj",
        r'(?P<site>if \(!\(upgradeValues \|> splitValuesByComma \|> "websocket"\.caseInsensitiveMatchAll\)\))',
        "WS client Upgrade validation vacuous-truth bypass: 'Upgrade: ,' yields empty list from splitValuesByComma and caseInsensitiveMatchAll([]) returns true (RFC 6455 §4.1).",
    )
    # 2. WebSocket client Sec-WebSocket-Accept vacuous-truth bypass
    note(
        "websocket.cj",
        r"(?P<site>if \(!\(acceptValues \|> splitValuesByComma \|> acceptValue\.matchAll\)\))",
        "WS client Sec-WebSocket-Accept SHA-1 bypass: 'Sec-WebSocket-Accept: ,' yields empty list from splitValuesByComma and matchAll([]) returns true (RFC 6455 §4.1).",
    )
    # 3. Failed WebSocket upgrade leaks TCP socket FD
    note(
        "websocket.cj",
        r"func responseAndThrows\([^)]*\)\s*\{.*?httpConn\.writeResponse\(respBuilder\.build\(\)\).*?(?P<site>ctx\.upgraded = true)\s*throw WebSocketException",
        "Socket/FD leak on rejected WS upgrade: responseAndThrows sets ctx.upgraded=true without closing the socket, so a handler catching WebSocketException causes HttpServer1.serve() to skip httpConn.close().",
    )
    # 4. Concurrent fragmented WebSocket data writes interleave on wire
    note(
        "websocket.cj",
        r"private func writeDataFrames\([^)]*\)[^{]*\{.*?(?P<site>writeFrame\(false, frameType, byteArray\.slice\(0, frameSize\), isClient\))",
        "Concurrent fragmented WS writes interleave data frames on the wire: writeMutex is only held per fragment inside writeFrame, not across writeDataFrames (RFC 6455 §5.4/§5.6).",
    )
    # 5. Unknown WS opcode uses 1003 instead of 1002
    note(
        "websocket.cj",
        r"if \(frame\.frameType == UnknownWebFrame\) \{\s*(?P<site>failTheWebSocketConnection\(WebSocketStatusCode\.UNSUPPORTED_DATA)",
        "Unknown/reserved WS opcode closes with 1003 UNSUPPORTED_DATA instead of 1002 PROTOCOL_ERROR (RFC 6455 §5.2/§7.4.1).",
    )
    # 6. WS MAX_FRAME_PAYLOAD_LENGTH off-by-one >=
    note(
        "websocket.cj",
        r"private func checkFramePayloadLimit\([^)]*\)\s*\{\s*(?P<site>if \(payloadLength >= MAX_FRAME_PAYLOAD_LENGTH\))",
        "Off-by-one '>=' rejects exact MAX_FRAME_PAYLOAD_LENGTH (20 MiB) frame as 'exceeds maximum'.",
    )
    # 7. CONNECT isAuthorityForm uses && instead of ||
    note(
        "http_server1_1.cj",
        r"func isAuthorityForm\([^)]*\)[^{]*\{.*?(?P<site>if \(!scheme\.isEmpty\(\) && !userInfo\.isEmpty\(\) && !path\.isEmpty\(\) && !query\.isNone\(\) && !fragment\.isNone\(\)\))",
        "CONNECT authority-form validation bypass: parseUrl prepends '//' so scheme is always empty, making the && conjunction dead code and accepting userinfo/path/query/fragment in CONNECT targets (RFC 9112 §3.2.3).",
    )
    # 8. Chunked accumulation Int64 overflow before maxRequestBodySize check
    note(
        "http_body.cj",
        r"let chunkSize = readChunkSize\(\)\s*(?P<site>this\.contentLength \+= chunkSize)\s*if \(maxRequestBodySize != 0 && this\.contentLength > maxRequestBodySize\)",
        "Chunked accumulation Int64 overflow: contentLength += chunkSize overflows before maxRequestBodySize check (e.g. chunk 1 + 0x7fffffffffffffff), throwing OverflowException (500) instead of 413.",
    )
    # 9. Empty chunk-size line throws HttpException (500) instead of HttpStatusException (400)
    note(
        "http_body.cj",
        r"private func readChunkSize\(\): Int64 \{\s*let line = readLine\(\)\s*(?P<site>let chunkSize = line\.splitFirst\(SEMICOLON\) \?\? throw HttpException\()",
        "Empty chunk-size line throws raw HttpException instead of HttpStatusException(400) when isReq==true, returning 500 Internal Server Error instead of 400 Bad Request.",
    )
    # 10. Expect: 100-continue sent after handler rejected request + 500 on bodyless Expect
    note(
        "http_server1_1.cj",
        r"func consumeRequestAndWriteResponse\([^)]*\)[^{]*\{\s*try \{\s*(?P<site>httpConn\.consumeRequest\(context\))\s*httpConn\.writeResponse\(context\)",
        "RFC 9110 §10.1.1 violation: consumeRequest runs before writeResponse, invoking HttpExpectBodyProvider.read() and sending '100 Continue' even when the handler already chose a rejection status (e.g. 401/403/413).",
    )
    note(
        "http_body.cj",
        r"class HttpExpectBodyProvider.*?case None =>\s*timer\.cancel\(\)\s*(?P<site>throw HttpException\(\"Content-length is missing\.\"\))",
        "Request with 'Expect: 100-continue' and no Content-Length/Transfer-Encoding throws raw HttpException (500) instead of 400/411.",
    )
    # 11. Trailing-comma Content-Length accepted
    note(
        "message_utils.cj",
        r"func checkFirstClStr\(cl: String\): \?Str \{.*?(?P<site>if \(first\.size \+ 1 < cl\.size\))",
        "Trailing-comma Content-Length bypass ('Content-Length: 5,' / '5, 5,'): checkFirstClStr skips trailing comma at cl.size-1 and Str.splitAllMatch ignores trailing empty element (RFC 9110 §8.6 discrepancy).",
    )
    # 12. Unvalidated non-final Transfer-Encoding accepted as plain chunked
    note(
        "utils.cj",
        r"(?P<site>func checkLastTeStr\(te: String\): Unit)",
        "Unvalidated non-final Transfer-Encoding codings (e.g. 'Transfer-Encoding: gzip, chunked' or 'bogus, chunked') are accepted as plain chunked without decoding or returning 501/400 (RFC 9112 §6.3).",
    )
    # 13. Client readTimer cancelled on 1xx and never re-armed
    note(
        "http_client1_1.cj",
        r'(?P<site>if \(method == "HEAD" \|\| \(statusCode / 100 == 1\) \|\| statusCode == 204 \|\| statusCode == 304\))\s*\{\s*readTimer\.cancel\(\)',
        "Client readTimer is cancelled on 1xx interim responses in getBodyProvider and never re-armed in process1xxResponse, leaving final response/body reads without timeout.",
    )
    # 14. Client pools unsolicited 101 Switching Protocols response when isUpgraded==false
    note(
        "http_client1_1.cj",
        r"if \(response\.body is HttpEmptyBody\) \{\s*(?P<site>if \(isUpgraded \|\| request\.method == \"CONNECT\"\))",
        "Unsolicited 101 Switching Protocols response to a non-upgrade request (isUpgraded==false) breaks out of process1xxResponse as HttpEmptyBody and is returned to the idle connection pool.",
    )
    return found


def tlc_command():
    if tlc := shutil.which("tlc"):
        return [tlc]
    java = os.getenv("JAVA") or shutil.which("java")
    jar = os.getenv("TLA2TOOLS_JAR")
    candidates = [
        HERE / "tla2tools.jar",
        Path((os.getenv("TLC_JAR") or os.getenv("TLA2TOOLS_JAR") or "tla2tools.jar")),
        Path("/usr/local/lib/tla2tools.jar"),
        Path("/usr/share/java/tla2tools.jar"),
        Path("/opt/tla2tools.jar"),
    ]
    if jar:
        candidates.insert(0, Path(jar))
    if java:
        for path in candidates:
            if path.is_file():
                return [shutil.which(java) or java, "-Xmx512m", "-XX:+UseParallelGC",
                        "-cp", str(path.resolve()), "tlc2.TLC"]
    return None


def check_tlc(expected_states: int, required: bool):
    cmd = tlc_command()
    if not cmd:
        if required:
            raise RuntimeError("TLC requested (--require-tlc) but java/tla2tools.jar unavailable")
        print("[SKIP] TLC unavailable (no java/tlc in PATH); Python BFS verified full TLA+ state graph")
        return None
    with tempfile.TemporaryDirectory(dir=HERE) as tmp:
        for suffix in (".tla", ".cfg"):
            shutil.copyfile(HERE / (MODEL + suffix), Path(tmp) / (MODEL + suffix))
        proc = subprocess.run(
            cmd + ["-workers", "1", "-deadlock", "-config", MODEL + ".cfg", MODEL],
            cwd=tmp,
            text=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            timeout=120,
        )
        assert proc.returncode == 0, f"TLC failed:\n{proc.stdout}"
        m = re.search(r"(\d+) distinct states found", proc.stdout)
        assert m, f"TLC distinct states missing:\n{proc.stdout}"
        tlc_states = int(m.group(1))
        assert tlc_states == expected_states, f"TLC {tlc_states} != BFS {expected_states}"
        print(f"[PASS] TLC nominal: {tlc_states} distinct states (matches BFS)")
        return tlc_states


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--stdx", default=os.getenv("STDX_ROOT", DEFAULT_STDX_ROOT))
    parser.add_argument("--require-tlc", action="store_true")
    args = parser.parse_args()

    t0 = time.monotonic()
    root = Path(args.stdx).resolve()
    files, n_files, n_syms = verify_anchors(root)
    states, edges, n_mutants = check_model()
    check_tlc(states, args.require_tlc)
    proved, neg_smt = check_smt()
    found = report_findings(files)
    dt = time.monotonic() - t0
    print(
        f"[DONE] stdx_http1_ws_deep PASS in {dt:.2f}s | "
        f"BFS={states} states ({edges} edges, {n_mutants} mutants) | "
        f"SMT={proved} proved + {neg_smt} neg | "
        f"anchors={n_files} files/{n_syms} symbols | "
        f"findings={len(found)}"
    )


if __name__ == "__main__":
    main()
