#!/usr/bin/env python3
"""Run the finite model, independent search, symbolic checks and source probes."""
import argparse
from collections import Counter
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
import collections_bfs
import check_spec_stdlib_collections_smt as smt
from replay import replay, SDK

HERE = Path(__file__).resolve().parent
DEFAULT = 'repos/cjcj-std'
BASE = Path('stdlib/libs/std/collection')
TLC = Path(os.getenv("TLC_HOME", ".tools/tla"))
MODEL = 'SpecStdlibCollections'


def source_root(arg):
    p = Path(arg).expanduser().resolve()
    for root in (p, *p.parents):
        if (root/BASE/'tree_map.cj').is_file() and p in (root,root/'stdlib',root/BASE):
            return root
    raise ValueError(f'No {BASE} under {p}')


def validate(root):
    manifest = json.loads((HERE/'anchors.json').read_text())
    sources = {}
    for row in manifest['anchors']:
        if row['model'] != MODEL+'.tla' or row['repo'] != 'cangjie-runtime':
            raise ValueError(row)
        relative = Path(row['file'])
        src = (root/relative).read_text()
        sources[relative.name] = src
        code = re.sub(r'/\*.*?\*/|//[^\n]*', '', src, flags=re.S)
        for name in row['symbols']:
            if not re.search(r'\b(?:class|struct|func|const|let|var|prop)\s+'+re.escape(name)+r'\b',code):
                raise ValueError(f'{relative} missing declaration {name}')
        for pattern in row['patterns']:
            if not re.search(pattern,code):
                raise ValueError(f'{relative} missing pattern {pattern}')
    if len(sources) != 6:
        raise ValueError('expected six source files')
    head = 'unversioned'
    if (root/'.git').exists():
        head = subprocess.check_output(['git','--no-optional-locks','-C',str(root),'rev-parse','HEAD'],
                                       text=True).strip()
    print(f'[PASS] {root} HEAD {head}  {len(sources)} files, '
          f'{sum(len(r["symbols"]) for r in manifest["anchors"])} declarations')
    print('TreeMap / TreeSet use degree-6 B-trees. Red-black checks are reference-only.')
    return sources


def tlc(fault, expected, counts):
    with tempfile.TemporaryDirectory(dir=HERE) as folder:
        wd = Path(folder)
        shutil.copyfile(HERE/(MODEL+'.tla'),wd/(MODEL+'.tla'))
        cfg = (HERE/(MODEL+'.cfg')).read_text()
        (wd/(MODEL+'.cfg')).write_text(cfg.replace('Fault = 0',f'Fault = {fault}'))
        java = os.environ.get('JAVA') or (str(TLC/'jre/bin/java') if (TLC/'jre/bin/java').is_file() else shutil.which('java'))
        jar = next((p for p in (os.environ.get('TLA2TOOLS_JAR'), str(TLC/'tla2tools.jar'), '/usr/local/lib/tla2tools.jar', '/usr/share/java/tla2tools.jar') if p and Path(p).is_file()), None)
        if not java or not jar:
            raise RuntimeError('TLC requires java and tla2tools.jar')
        args = [str(java),'-XX:-UsePerfData','-XX:+UseParallelGC','-Xmx384m',
                '-Djava.io.tmpdir='+folder,'-Duser.home='+folder,'-cp',str(jar),
                'tlc2.TLC','-workers','1','-fp','0','-seed','42','-cleanup','-noGenerateSpecTE']
        if not fault:
            args += ['-dump','graph']
        run = subprocess.run(args+[MODEL],cwd=wd,env=dict(os.environ,TMPDIR=folder,HOME=folder),
                             text=True,stderr=subprocess.STDOUT,stdout=subprocess.PIPE,timeout=120)
        out = run.stdout
        if fault:
            if not run.returncode or f'Invariant {expected} is violated' not in out:
                raise RuntimeError(out[-2500:])
            print(f'[PASS] TLC negative control {fault} violated {expected}')
            return
        if run.returncode or 'No error has been found' not in out:
            raise RuntimeError(out[-2500:])
        dump = (wd/'graph.dump').read_text()
        observed = Counter(re.findall(r'kind = "(\w+)"',dump))
        if observed != counts:
            raise RuntimeError(f'TLC {observed} vs independent BFS {counts}')
        print(f'[PASS] TLC Representation, Soundness, Completeness. '
              f'{sum(observed.values())} distinct states agree with BFS by family.')


def findings(src, output):
    events = set(output.splitlines())
    if 'source-ok' not in events:
        raise RuntimeError(f'incomplete source replay {output}')
    print('[PASS] Cangjie source replay including 432 inserts and deletes, '
          'balance, ranges, linked split, clone and nested entryView resize')
    reported = 0
    def report(event, file, start, token, message, flag='UNSOUND'):
        nonlocal reported
        if event not in events:
            return
        code = src[file]
        pos = code.index(token,code.index(start))
        number = code.count('\n',0,pos)+1
        location = BASE / ('concurrent' if file==chm else '') / file
        print(f'[FIND-{flag}] {location}:{number}  {message}')
        reported += 1

    tree, array, chm = 'tree_map.cj','array_list.cj','concurrent_hash_map.cj'
    for n, marker in [(11,'splitNode(newNode, this.root, 0)'),(17,'splitNode(node, child, index)')]:
        report(f'map-cme-{n}',tree,marker,'this.modCount++',
               f'Updating key {n-1} in {n} sorted entries splits a full '
               f'{"root" if n==11 else "child"} and invalidates an iterator despite unchanged keys.', 'FP')
    if {'set-cme-11','set-cme-17'} & events:
        report(next(iter({'set-cme-11','set-cme-17'} & events)),'tree_set.cj',
               'public func add(element:', 'this.myMap.add',
               'Duplicate add returns false but a split makes backward().next() throw CME.', 'FP')
    report('reduce=5',tree,'public func reduce(', 'curNode.entries[0].value',
           'reduce(keepLeft) on 0 through 11 yields root value 5 instead of first value 0.')
    report('self-remove=4','tree_set.cj','public func remove(all!', 'myMap.remove(all: all)',
           'remove(all: self) removes one of five keys then throws CME on its own iterator.')
    report('absent-start',array,'private func rangeSlice(', 'range.start < 0',
           'slice rejects omitted lower bound with raw start -1 and exclusive end 2. Expected [1,2].','FP')
    report('negative-empty',array,'public func remove(range:', 'if (start >= end)',
           'remove(-1..-1) bypasses the documented negative-bound exception.')
    report('closed-overflow',array,'public func remove(range:', 'end = end + 1',
           'remove(0..=Int64.Max) throws OverflowException before the documented bounds check.')
    report('omitted-overflow',array,'public func remove(range:', 'end = end + 1',
           'A closed range with hasEnd=false and raw end Int64.Max overflows before defaulting to size.','FP')
    report('partial=2,2,3',array,'public func removeIf(', 'data.setUnchecked(i, item)',
           'removeIf drops 1, keeps 2, then throws on 3. [1,2,3] becomes [2,2,3]'+
           (' and an existing iterator reads 2 without CME.' if 'iterator=2' in events else '.'))
    report('reserve=8->12','array_deque.cj','public func reserve(', 'let free =',
           'Conditional on a no-reallocation reserve contract. reserve(8) omits the spare slot, '
           'so the eighth insertion grows capacity from 8 to 12.')
    report('replace=false,2',chm,'func copyReplace(', 'atomic_ref_entries.store(copyEntries)',
           'Deprecated replace callback adds colliding B while replacing A. B disappears, size stays 2.')
    report('remove=false,1',chm,'func copyRemoveWith(', 'atomic_ref_entries.store(None)',
           'Deprecated remove predicate adds colliding B then accepts removal of A. Both vanish, size stays 1.')
    print(f'[INFO] {reported} non-blocking source observations')


def main():
    begin = time.monotonic()
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--stdlib',default=os.getenv('STDLIB_ROOT',DEFAULT))
    args = parser.parse_args()
    if not __debug__:
        raise RuntimeError('Run without -O so BFS assertions are enabled')
    root = source_root(args.stdlib)
    src = validate(root)
    counts = collections_bfs.verify()
    print('[PASS] Independent BFS and two negative controls',counts)
    tlc(0,None,counts)
    tlc(1,'Soundness',counts)
    tlc(2,'Completeness',counts)
    smt.main()
    sdk_path = Path(os.getenv('COLLECTIONS_SDK', SDK))
    if (sdk_path / 'bin/cjc').is_file():
        findings(src, replay(root/BASE, sdk_path))
    else:
        print(f'[SKIP] Cangjie SDK unavailable at {sdk_path}; skipping live source replay')
    print(f'[PASS] collections suite completed in {time.monotonic()-begin:.2f}s')


if __name__ == '__main__':
    main()
