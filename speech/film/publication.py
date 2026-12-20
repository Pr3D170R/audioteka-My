"""Prepare chapter publications from current Git revisions in isolated worktrees."""

from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
import json
import os
import subprocess
import tempfile


class PublicationError(RuntimeError):
    pass


class RemoteChanged(PublicationError):
    pass


@dataclass(frozen=True)
class RemoteSnapshot:
    main_sha: str
    branch_sha: str | None


class PublicationRepository:
    def __init__(self, path, branch, base_branch='main', remote='origin'):
        self.path = Path(path).resolve()
        self.branch = branch
        self.base_branch = base_branch
        self.remote = remote
        self.environment = os.environ.copy()
        self.environment['GIT_TERMINAL_PROMPT'] = '0'
        self.git('rev-parse', '--show-toplevel')
        for name in (branch, base_branch):
            self.git('check-ref-format', '--branch', name)
        if branch == base_branch:
            raise PublicationError('Для публикаций нужна отдельная ветка от main.')

    def git(self, *arguments, cwd=None, check=True):
        result = subprocess.run(
            ['git', '-C', str(cwd or self.path), *arguments],
            env=self.environment, capture_output=True, text=True, timeout=120,
        )
        if check and result.returncode:
            raise PublicationError(result.stderr.strip() or result.stdout.strip())
        return result.stdout.strip() if check else result

    def require_clean(self):
        if self.git('status', '--porcelain', '--untracked-files=normal'):
            raise PublicationError('Сохраните изменения рабочей копии перед публикацией.')

    def remote_tip(self, name):
        result = self.git(
            'rev-parse', '--verify', f'refs/remotes/{self.remote}/{name}', check=False,
        )
        return result.stdout.strip() if result.returncode == 0 else None

    def snapshot(self):
        self.git('fetch', '--prune', self.remote)
        main_sha = self.remote_tip(self.base_branch)
        if not main_sha:
            raise PublicationError(f'Ветка {self.base_branch} отсутствует на {self.remote}.')
        return RemoteSnapshot(main_sha, self.remote_tip(self.branch))

    def require_current(self, expected, branch_sha):
        current = self.snapshot()
        if current.main_sha != expected.main_sha or current.branch_sha != branch_sha:
            raise RemoteChanged('Ветки изменились. Подготовка будет повторена на актуальном коде.')

    @contextmanager
    def workspace(self, snapshot):
        with tempfile.TemporaryDirectory(prefix='film-publication-', dir=self.path.parent) as temp:
            folder = Path(temp)
            added = False
            try:
                self.git('worktree', 'add', '--detach', '--no-checkout', str(folder),
                         snapshot.branch_sha or snapshot.main_sha)
                added = True
                self.git('sparse-checkout', 'set', '--no-cone', '/*', '!/speech/', cwd=folder)
                self.git('checkout', '--detach', snapshot.branch_sha or snapshot.main_sha, cwd=folder)
                # Git retains both branches' changes or reports a conflict. No side is replaced.
                merge = self.git('merge', '--no-edit', '--no-commit', snapshot.main_sha,
                                 cwd=folder, check=False)
                if merge.returncode:
                    conflicts = self.git('diff', '--name-only', '--diff-filter=U', cwd=folder).splitlines()
                    # This file is generated below from merged source catalogues and templates.
                    if conflicts != ['public/index.html']:
                        raise PublicationError(merge.stderr.strip() or merge.stdout.strip())
                    self.git('restore', '--source', snapshot.main_sha, '--staged', '--worktree',
                             'public/index.html', cwd=folder)
                yield folder
            finally:
                if added:
                    self.git('worktree', 'remove', '--force', str(folder), check=False)

    def commit(self, folder, chapter):
        self.git('add', '--all', '--sparse', cwd=folder)
        changed = self.git('diff', '--cached', '--quiet', check=False, cwd=folder)
        merging = self.git('rev-parse', '--verify', 'MERGE_HEAD', check=False, cwd=folder)
        if changed.returncode or merging.returncode == 0:
            self.git('commit', '-m', f'Publish film chapter {chapter} on current catalogue', cwd=folder)
        if self.git('status', '--porcelain', cwd=folder):
            raise PublicationError('После коммита остались несохранённые файлы сборки.')
        return self.git('rev-parse', 'HEAD', cwd=folder)

    def push(self, folder, snapshot, commit_sha):
        self.require_current(snapshot, snapshot.branch_sha)
        result = self.git('push', self.remote, f'HEAD:refs/heads/{self.branch}',
                          cwd=folder, check=False)
        if result.returncode:
            current = self.snapshot()
            if current != snapshot:
                raise RemoteChanged('Ветка изменилась во время push. Повторяем подготовку.')
            raise PublicationError(result.stderr.strip())
        self.require_current(snapshot, commit_sha)


def read_json(path):
    return json.loads(Path(path).read_text(encoding='utf-8'))


def write_json(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + '.tmp')
    temporary.write_text(json.dumps(value, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    temporary.replace(path)


def apply_chapter(folder, chapter, entry, audit):
    path = folder / 'film-assets.json'
    manifest = read_json(path)
    before = dict(manifest)
    manifest[str(chapter)] = entry
    write_json(path, manifest)
    write_json(folder / 'speech' / 'film' / 'completed' / f'{chapter}.json', audit)
    return before


def check_preserved_catalogue(folder, previous_films, chapter, entry, catalogue):
    films = read_json(folder / 'film-assets.json')
    if films.get(str(chapter)) != entry:
        raise PublicationError('Сборка изменила запись публикуемой главы.')
    for number, previous in previous_films.items():
        if number != str(chapter) and films.get(number) != previous:
            raise PublicationError(f'Сборка потеряла film-главу {number}.')
    for name, previous in catalogue.items():
        if read_json(folder / name) != previous:
            raise PublicationError(f'Сборка изменила исходный каталог {name}.')


def publish_revision(repository, chapter, entry, audit, build, deploy, verify,
                     checkpoint, dry_run=False, attempts=3):
    """Publish a data delta, rebuilding after concurrent Git changes."""
    repository.require_clean()
    publisher_sha = repository.git('rev-parse', 'HEAD')
    for attempt in range(1, attempts + 1):
        snapshot = repository.snapshot()
        revision = {
            'chapter': chapter, 'attempt': attempt, 'base_main_sha': snapshot.main_sha,
            'base_branch_sha': snapshot.branch_sha, 'publisher_sha': publisher_sha,
        }
        checkpoint({**revision, 'stage': 'preparing'})
        try:
            with repository.workspace(snapshot) as folder:
                catalogue = {name: read_json(folder / name)
                             for name in ('release-assets.json', 'extra.json', 'media.json')
                             if (folder / name).exists()}
                previous = apply_chapter(folder, chapter, entry, audit)
                build(folder)
                check_preserved_catalogue(folder, previous, chapter, entry, catalogue)
                repository.require_current(snapshot, snapshot.branch_sha)
                if dry_run:
                    checkpoint({**revision, 'stage': 'dry-run-complete'})
                    return revision
                commit_sha = repository.commit(folder, chapter)
                revision['commit_sha'] = commit_sha
                repository.push(folder, snapshot, commit_sha)
                checkpoint({**revision, 'stage': 'committed'})
                repository.require_current(snapshot, commit_sha)
                deployment = deploy(folder, commit_sha)
                checkpoint({**revision, 'stage': 'deployed', **deployment})
                # A main update during deployment is reconciled before a success marker.
                repository.require_current(snapshot, commit_sha)
                verify(entry)
                repository.require_current(snapshot, commit_sha)
                checkpoint({**revision, 'stage': 'published', 'deployed_sha': commit_sha,
                            **deployment})
                return {**revision, 'deployed_sha': commit_sha, **deployment}
        except RemoteChanged as error:
            checkpoint({**revision, 'stage': 'retry', 'error': str(error)})
            if attempt == attempts:
                raise PublicationError('Ветки продолжают изменяться. Аудио сохранено, '
                                       'успех публикации не подтверждён.') from error
    raise PublicationError('Публикация не завершена.')
