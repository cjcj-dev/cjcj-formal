"""Exhaustive search over driver temp file sessions. snapshot.py checks the modelled source."""
from collections import namedtuple

from allocator import paths

THREADS, SESSIONS, FILES = 2, 3, 3
UNSCOPED = 0

# outer is the enclosing session, directory its temporary directory, files the registered
# paths and created the number of files made there. A path is a directory and a stem.
# owners[file] is the innermost open session of the compilation that created the file.
# disk holds (path, file), so a second writer of a path replaces the first file.
Session = namedtuple('Session', 'thread outer closed deleted directory files created')
State = namedtuple('State', 'sessions current live disk owners')
START = State((Session(None, None, False, False, 0, frozenset(), 0),), (None,)*THREADS, frozenset(), frozenset(), ())


class Model:
    def __init__(self, mutant=None):
        self.mutant = mutant

    def active(self, state, thread):
        """TempFileManager.Current: skip sessions that closed out of order."""
        session = state.current[thread]
        while session is not None and state.sessions[session].closed and self.mutant != 'stale_outer':
            session = state.sessions[session].outer
        return session

    def update(self, state, index, **fields):
        sessions = list(state.sessions)
        sessions[index] = sessions[index]._replace(**fields)
        return state._replace(sessions=tuple(sessions))

    def bind(self, state, thread, session):
        current = list(state.current)
        current[thread] = session
        return state._replace(current=tuple(current))

    def directory(self, state):
        """InitTempDir retries until it creates a directory. A name is free again once deleted.

        Names are interchangeable, so the first free one stands for every random choice.
        """
        held = {session.directory for session in state.sessions if not session.deleted}
        if self.mutant == 'shared_directory':
            return 1
        return next(name for name in range(SESSIONS + 1) if name not in held)

    def open(self, state, thread):
        index = len(state.sessions)
        session = Session(thread, self.active(state, thread), False, False, self.directory(state), frozenset(), 0)
        state = state._replace(sessions=state.sessions + (session,), live=state.live | {index})
        if self.mutant == 'singleton':
            # The former manager was shared, and Init dropped its file list.
            return self.update(state, UNSCOPED, files=frozenset(), deleted=False)
        return self.bind(state, thread, index)

    def create(self, state, owner, session):
        """Register the path, then create the file."""
        session = UNSCOPED if session is None or self.mutant == 'singleton' else session
        # Stems repeat across sessions. allocator.py covers equal stems inside one session.
        directory, files, created = state.sessions[session][-3:]
        path = directory, created
        state = self.update(state, session, files=files | {path}, created=created + 1)
        disk = frozenset(entry for entry in state.disk if entry[0] != path) | {(path, len(state.owners))}
        return state._replace(disk=disk, owners=state.owners + (owner,))

    def begin_close(self, state, index):
        thread = state.sessions[index].thread
        state = self.update(state, index, closed=True)
        if self.mutant == 'early_unregister':
            state = state._replace(live=state.live - {index})
        return self.bind(state, thread, self.active(state, thread))

    def delete(self, state, index):
        """The deleteState exchange lets one caller remove the files of a session."""
        if state.sessions[index].deleted:
            return state
        disk = frozenset(entry for entry in state.disk if entry[0] not in state.sessions[index].files)
        return self.update(state._replace(disk=disk), index, deleted=True)

    def end_close(self, state, index):
        if self.mutant == 'singleton':
            state = self.update(self.delete(state, UNSCOPED), index, deleted=True)
        else:
            state = self.delete(state, index)
        return state._replace(live=state.live - {index})

    def signal(self, state):
        swept = [UNSCOPED] if self.mutant == 'own_sweep' else [UNSCOPED, *sorted(state.live)]
        for index in swept:
            state = self.delete(state, index)
        return state

    def steps(self, state):
        for thread in range(THREADS):
            opened = [i for i, s in enumerate(state.sessions) if s.thread == thread and not s.closed]
            if len(state.sessions) <= SESSIONS:
                yield f'open {thread}', self.open(state, thread)
            if opened and len(state.owners) < FILES:
                owner, session = opened[-1], self.active(state, thread)
                yield f'create {thread}', self.create(state, owner, session)
                # A tool worker has no session of its own and is bound to its compilation.
                worker = UNSCOPED if self.mutant == 'unbound_worker' else session
                yield f'worker {thread}', self.create(state, owner, worker)
        for index, session in enumerate(state.sessions[1:], 1):
            if not session.closed:
                yield f'begin_close {index}', self.begin_close(state, index)
            elif not session.deleted:
                yield f'end_close {index}', self.end_close(state, index)

    def violations(self, state):
        found, present = set(), {file for _, file in state.disk}
        for file, owner in enumerate(state.owners):
            session = state.sessions[owner]
            if session.deleted and file in present:
                found.add('leak')
            if not session.closed and file not in present:
                found.add('lost')
        if self.signal(state).disk:
            found.add('unswept')
        return found

    def search(self, wanted=('lost', 'leak', 'unswept')):
        """Visit every reachable state, shortest histories first, until a wanted violation."""
        parents, frontier = {START: None}, [START]
        for state in frontier:
            broken = self.violations(state).intersection(wanted)
            if broken:
                history = []
                while parents[state]:
                    state, step = parents[state]
                    history.append(step)
                return sorted(broken), ' > '.join(reversed(history))
            for step, following in self.steps(state):
                if following not in parents:
                    parents[following] = state, step
                    frontier.append(following)
        return [], len(parents)


def sessions():
    broken, states = Model().search()
    if broken:
        raise AssertionError((broken, states))
    print(f'[PASS] temp.sessions/fixed: {states} states, no file lost, leaked or unswept')
    for mutant, wanted in [('singleton', 'lost'), ('singleton', 'leak'), ('unbound_worker', 'leak'),
                           ('stale_outer', 'leak'), ('own_sweep', 'unswept'), ('early_unregister', 'unswept'),
                           ('shared_directory', 'lost')]:
        broken, history = Model(mutant).search([wanted])
        if not broken:
            raise AssertionError((mutant, wanted, history))
        print(f'[PASS] temp.{mutant}/neg: {wanted} after {history}')


if __name__ == '__main__':
    sessions()
    paths()
