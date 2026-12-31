"""Run only the workspace compiler, using the SDK for its libraries and tools."""
import os
import re
import subprocess
import tempfile
from pathlib import Path

ROOT = Path(os.environ.get('CJCJ_ROOT', '/root/cj_build/wt_010_cjcj'))
SPEC = Path(os.environ.get('CANGJIE_SPEC_DOCS', '/tmp/cangjie_spec/docs'))
SDK = Path(os.environ.get('CANGJIE_SDK', '/tmp/final_stack_v5/sdk/cangjie'))
TMP = Path(os.environ.get('TMPDIR', tempfile.gettempdir()))
CJC = ROOT/'target/release/bin/cjc'
os.environ.setdefault('TMPDIR', str(TMP))


class Driver:
    def __init__(self, work):
        self.work = work
        home = work/'sdk'
        (home/'bin').mkdir(parents=True)
        for item in SDK.iterdir():
            if item.name != 'bin':
                (home/item.name).symlink_to(item)
        for name in ('cjc', 'cjc-frontend'):
            (home/'bin'/name).symlink_to(CJC)
        libs = ('runtime/lib/linux_x86_64_cjnative', 'lib/linux_x86_64_cjnative', 'tools/lib')
        self.env = dict(os.environ, CANGJIE_HOME=str(home), HOME=str(work), cjProcessorNum="2",
                        LD_LIBRARY_PATH=':'.join(str(home/lib) for lib in libs),
                        PATH=str(home/'bin')+':'+os.environ['PATH'])
        self.compiler = str(home/'bin/cjc')

    def invoke(self, directory, *args):
        p = subprocess.run(args, cwd=directory, env=self.env, text=True, timeout=120,
                           stderr=subprocess.STDOUT, stdout=subprocess.PIPE)
        return p.returncode, re.sub(r'\x1b\[[0-9;]*m', '', p.stdout).strip()

    def compile(self, name, files, flags=('--output-type=obj',)):
        directory = self.work/name
        directory.mkdir(exist_ok=True)
        for path, source in files.items():
            (directory/path).write_text(source+'\n')
        return self.invoke(directory, self.compiler, "-j", "2", *flags, *files)
