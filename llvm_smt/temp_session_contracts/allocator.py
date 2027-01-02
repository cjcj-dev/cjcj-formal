"""Output paths chosen inside one driver session, run over every bounded build configuration."""
from collections import namedtuple
from itertools import permutations, product

CACHE, PRIVATE = '.cached', 'private'
SUFFIX = {'bc': '.bc', 'opt': '.opt.bc', 'asm': '.s', 'obj': '.o'}
# save is the directory of --save-temps or None. link is how the object input is passed.
Build = namedtuple('Build', 'save package partitions merge foreign link object')
# stem is TempFileInfo.fileName, which survives a renamed path. content identifies the writer.
File = namedtuple('File', 'stem path foreign content')


def stem(path):
    return path.rsplit('/', 1)[-1].rsplit('.', 1)[0]


def cached(name):
    """GetHashedObjFileName."""
    return f'{CACHE}/h({name}).o'


# Entries of earlier builds: another package and one code generation unit.
RETAINED = cached('old'), f'{CACHE}/0-unit_h.cgu.o'
LINKS = 'object', '--link-option', '--link-option=', '--link-options'


def originals(build):
    """Files of the user and of earlier builds. Each one holds its own path, whatever the build writes."""
    return {path: path for path in (*build.foreign, *[build.object]*bool(build.link), *RETAINED)}


def cache_entries(build):
    """Object cache paths that the build writes. Merged partitions only store the package object."""
    merges = build.merge and len(build.partitions) > 1
    return {cached(name) for name in ([build.package] if merges else build.partitions)}


class Driver:
    def __init__(self, build, mutant=None, session=0):
        self.build, self.mutant, self.session = build, mutant, session
        self.directory = build.save or f'{PRIVATE}{session}'
        self.saves_into_cache = build.save == CACHE and mutant != 'cache_directory'
        self.fresh = 0
        self.disk = originals(build)
        self.stored = {}
        self.saved = set()
        self.reads, self.writes, self.broken = set(), set(), []
        if build.save:
            self.init()

    def init(self):
        """TempFileManager.Init with saveTemps."""
        link, path = self.build.link, self.build.object
        if self.mutant != 'bitcode_inputs':
            self.saved.update(self.build.foreign)
        if link == 'object' and self.mutant != 'object_inputs':
            self.saved.add(path)
        if link in ('--link-option', '--link-option=') and self.mutant != 'link_option':
            self.reserve(path if link == '--link-option' else '--just-symbols=' + path)
        if link == '--link-options' and self.mutant != 'link_options':
            for option in f'--start-group {path} --end-group'.split(' '):
                self.reserve(option)

    def reserve(self, option):
        """ReserveLinkInput."""
        self.saved.add(option)
        if '=' in option and self.mutant != 'option_value':
            self.saved.add(option.split('=', 1)[1])

    def unique(self, kind, name):
        """CreateUniqueTempFileInfo: createTemp returns a directory that did not exist."""
        self.fresh += 1
        return f'{self.directory}/{self.session}#{self.fresh}/{name}{SUFFIX[kind]}'

    def temp(self, kind, name):
        """CreateTempFileInfo and CreateTempBcFileInfo."""
        path = f'{self.directory}/{name}{SUFFIX[kind]}'
        if self.build.save and (self.saves_into_cache or path in self.saved):
            path = self.unique(kind, name)
        if kind == 'bc' and self.build.save and self.mutant != 'frontend_bitcode':
            self.saved.add(path)
        return path

    def backend(self, files, kind):
        """One batch of CreateBackendOutput. Frontend files precede foreign ones."""
        claimed, outputs, tools = set(), [], []
        for file in files:
            path = self.temp(kind, file.stem)
            first = path not in claimed
            claimed.add(path)
            if file.foreign and not first and self.mutant != 'batch_claim':
                path = self.unique(kind, file.stem)
            output = File(file.stem, path, file.foreign, f'{kind}({file.content})')
            outputs.append(output)
            tools.append(([file], path, output.content))
        self.run(tools)
        return outputs

    def run(self, tools):
        """Tools of one batch run in parallel, and batches run in order."""
        for index, (sources, path, content) in enumerate(tools):
            others = tools[:index] + tools[index + 1:]
            if path in {other[1] for other in others}:
                self.broken.append(f'{path} has two writers in one batch')
            if path in {source.path for tool in tools for source in tool[0]}:
                self.broken.append(f'{path} is read and written in one batch')
        for sources, path, content in tools:
            self.read(sources)
        for sources, path, content in tools:
            self.writes.add(path)
            self.disk[path] = content

    def read(self, sources):
        for source in sources:
            self.reads.add(source.path)
            if self.disk.get(source.path) != source.content:
                self.broken.append(f'{source.path} holds {self.disk.get(source.path)}, not {source.content}')

    def execute(self):
        build = self.build
        frontend = [File(name, self.temp('bc', name), False, f'bc({name})') for name in build.partitions]
        self.run([([], file.path, file.content) for file in frontend])
        modules = self.backend(frontend + [File(stem(path), path, True, path) for path in build.foreign], 'opt')
        if build.save:
            self.backend(modules, 'asm')
        objects = self.backend(modules, 'obj')
        own = [file for file in objects if not file.foreign]
        # GenerateObjectCacheCopies leaves merged partitions to the package object.
        merges = build.merge and len(own) > 1
        copies = [] if merges else objects if self.mutant == 'foreign_cache' else own
        self.run([([file], cached(stem(file.path)), file.content) for file in copies])
        self.stored.update({cached(file.stem): file.content for file in own if not merges})
        if merges:
            # PackageObjectPath, formerly joined to the directory of the first partition.
            joined = own[0].path.rsplit('/', 1)[0] + f'/{build.package}.o'
            path = joined if self.mutant == 'merge_path' else self.temp('obj', build.package)
            merged = File(build.package, path, False, 'merged')
            self.run([(own, path, merged.content)])
            # GenerateObjectCacheCopies left this entry to the merge step.
            self.run([([merged], cached(build.package), merged.content)])
            self.stored[cached(build.package)] = merged.content
        elif build.merge:
            self.read(objects[:1])
        else:
            objects += [File(None, path, True, path) for path in [build.object]*bool(build.link)]
            self.read(objects)
        # A cache entry and an input can share a path, so what the build stores must not redefine the input.
        inputs = originals(build)
        if self.mutant == 'shared_expectation':
            inputs |= self.stored
        for path, content in inputs.items():
            if self.disk[path] != content:
                self.broken.append(f'{path} was replaced by {self.disk[path]}')
        for path, content in self.stored.items():
            if self.disk[path] != content:
                self.broken.append(f'{path} holds {self.disk[path]}, not {content}')
        return self


def builds(saves=(None, 'tmp', CACHE)):
    packages = [('unit', ('unit',)), ('unit', ('0-unit', '1-unit')), ('unit.opt', ('unit.opt',))]
    for save in saves:
        near = save or 'tmp'
        modules = [f'{near}/unit.bc', f'{near}/unit.opt.bc', 'ext/unit.bc', 'lib/unit.bc', 'ext/h(unit).bc',
                   'ext/h(old).bc', 'ext/0-unit_h.cgu.bc']
        foreign = [chosen for size in range(3) for chosen in permutations(modules, size)]
        links = [(None, None)] + [(link, f'{near}/{name}.o') for link in LINKS for name in ('unit', '0-unit', 'unit.opt')]
        for (package, partitions), merge, chosen, (link, path) in product(packages, (False, True), foreign, links):
            yield Build(save, package, partitions, merge, chosen, link, path)


def cache_inputs():
    """Builds whose object input lies in the object cache."""
    entries = [cached(name) for name in ('unit', '0-unit', '1-unit', 'unit.opt')] + [*RETAINED]
    for build in builds():
        if build.link is None:
            for link, path in product(LINKS, entries):
                yield build._replace(link=link, object=path)


def suffix_alias(build):
    """Without --save-temps nothing reserves frontend bitcode, and .opt.bc also ends in .bc.

    The source does not separate unit.opt + .bc from unit + .opt.bc in the private directory.
    """
    produced = {name + SUFFIX['bc'] for name in build.partitions}
    return not build.save and any(stem(path) + SUFFIX['opt'] in produced for path in build.foreign)


def footprint(session, save):
    """Paths read and written by every build of a session, outside its own cache namespace."""
    reads, writes = set(), set()
    for build in builds([save]):
        driver = Driver(build, session=session).execute()
        reads |= driver.reads
        writes |= driver.writes
    return tuple({path for path in paths if not path.startswith(CACHE)} for paths in (reads, writes))


def conflicts(left, right):
    """Builds commute in every schedule when neither writes what the other reads or writes."""
    return left[1] & (right[0] | right[1]) | right[1] & left[0]


def paths():
    checked = [build for build in builds() if not suffix_alias(build)]
    renamed = 0
    for build in checked:
        driver = Driver(build).execute()
        if driver.broken:
            raise AssertionError((build, driver.broken))
        renamed += driver.fresh > 0
    print(f'[PASS] temp.paths/fixed: {len(checked)} builds, {renamed} with renamed outputs, every read sees its own writer')
    for mutant in ('bitcode_inputs', 'object_inputs', 'link_option', 'option_value', 'link_options', 'cache_directory',
                   'frontend_bitcode', 'batch_claim', 'merge_path', 'foreign_cache'):
        found = ((build, broken) for build in checked if (broken := Driver(build, mutant).execute().broken))
        build, broken = next(found, (None, None))
        if not build:
            raise AssertionError((mutant, 'no collision'))
        print(f'[PASS] temp.path_{mutant}/neg: {broken[0]} in {tuple(build)}')
    # The excluded builds are a boundary of the source, so each one must really collide.
    excluded = [build for build in builds() if suffix_alias(build)]
    for build in excluded:
        if not Driver(build).execute().broken:
            raise AssertionError((build, 'excluded without a collision'))
    print(f'[PASS] temp.path_suffix_alias/neg: {len(excluded)} builds, {Driver(excluded[0]).execute().broken[0]} '
          f'in {tuple(excluded[0])}')

    for first, second in [(None, None), (None, 'out'), ('tmp', 'out')]:
        shared = conflicts(footprint(0, first), footprint(1, second))
        if shared:
            raise AssertionError((first, second, sorted(shared)))
    print('[PASS] temp.schedules/fixed: builds with separate directories share no written path')
    shared = conflicts(footprint(0, 'tmp'), footprint(1, 'tmp'))
    if not shared:
        raise AssertionError('a shared save directory has no conflict')
    print(f'[PASS] temp.shared_save_directory/neg: {len(shared)} paths in common, such as {min(shared)}')

    cache_writes()


def cache_writes():
    """The cache copies ignore the reserved inputs, so exactly the inputs at a written entry are lost."""
    kept, replaced = 0, []
    for build in cache_inputs():
        driver = Driver(build).execute()
        broken, written = driver.broken, build.object in cache_entries(build)
        lost = [failure for failure in broken if failure.startswith(f'{build.object} was replaced by ')]
        if written != (driver.disk[build.object] != build.object) or written != bool(lost):
            raise AssertionError((build, broken))
        if written:
            replaced.append((build, lost[0]))
        elif not suffix_alias(build):
            if broken:
                raise AssertionError((build, broken))
            kept += 1
    print(f'[PASS] temp.cache_inputs/fixed: {kept} builds with an object input at another cache entry keep it')
    build, failure = replaced[0]
    print(f'[PASS] temp.cache_input_overwrite/neg: {len(replaced)} builds, {failure} in {tuple(build)}')
    missed = [build for build, _ in replaced if not Driver(build, 'shared_expectation').execute().broken]
    if not missed:
        raise AssertionError('a shared expectation hides no overwrite')
    print(f'[PASS] temp.cache_shared_expectation/neg: {len(missed)} overwrites unnoticed, such as {tuple(missed[0])}')
