"""Compile the pinned collection bodies in an isolated Cangjie package."""
import ctypes
import os
from pathlib import Path
import subprocess
import tempfile

HERE = Path(__file__).resolve().parent
SDK = Path('/root/cj_build/v3_build_work/wave3_cjcj/sdk/cangjie')

def confine():
    # Linux x86-64 Landlock. Restrict all filesystem writes to the temporary cwd.
    libc = ctypes.CDLL(None, use_errno=True)
    mask = (1 << 15) - 1 - 1 - 4 - 8
    rules = libc.syscall(444, ctypes.byref(ctypes.c_uint64(mask)), 8, 0)
    directory = os.open('.', os.O_PATH)
    rule = (ctypes.c_uint64 * 2)(mask, directory)
    if (rules < 0 or libc.syscall(445, rules, 1, ctypes.byref(rule), 0)
            or libc.prctl(38, 1, 0, 0, 0) or libc.syscall(446, rules, 0)):
        raise OSError(ctypes.get_errno(), 'Landlock')
    os.close(rules)
    os.close(directory)

def replay(collection, sdk=SDK):
    with tempfile.TemporaryDirectory(dir=HERE) as wd:
        lib = 'linux_x86_64_cjnative'
        env = dict(os.environ, HOME=wd, TMPDIR=wd, TMP=wd, TEMP=wd,
                   CANGJIE_HOME=str(sdk), PATH=f'{sdk}/bin:/usr/bin:/bin',
                   LD_LIBRARY_PATH=f'{sdk}/runtime/lib/{lib}:{sdk}/lib/{lib}:{sdk}/tools/lib')
        def run(*args):
            out = subprocess.run(args, cwd=wd, env=env, preexec_fn=confine, timeout=15,
                                 stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
            if out.returncode:
                raise RuntimeError(out.stdout[:3500])
            return out.stdout
        for name in ('array_list','array_deque','tree_map','tree_set','linked_list','concurrent/concurrent_hash_map'):
            src = (collection / (name+'.cj')).read_text()
            src = src.replace('package std.collection.concurrent', 'package probes\nimport std.collection.concurrent.ConcurrentMap')
            src = src.replace('package std.collection', 'package probes\nimport std.collection.*')
            Path(wd, Path(name).name+'.cj').write_text(src.replace('getUnchecked(', 'probeRead(').replace('setUnchecked(', 'probeWrite('))
        Path(wd,'main.cj').write_text((HERE/'probes.cj').read_text())
        run('cjc','--experimental','--enable-local-mode','-p','.', '--cfg','local_mode_api=off', '-o','probe')
        return run('./probe')

if __name__ == '__main__':
    print(replay(Path(os.environ['C'])))
