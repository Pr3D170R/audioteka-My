"""Offline regression tests using real Git merges and pushes to temporary remotes."""
import json
from pathlib import Path
import subprocess
import tempfile
import unittest

from publication import PublicationError, PublicationRepository, publish_revision, read_json, write_json


class PublicationTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.remote = self.root / 'remote.git'
        self.git(self.root, 'init', '--bare', str(self.remote))
        self.source = self.root / 'source'
        self.git(self.root, 'clone', str(self.remote), str(self.source))
        self.git(self.source, 'checkout', '-b', 'main')
        self.identity(self.source)
        for name in ('film-assets.json', 'release-assets.json', 'extra.json', 'media.json'):
            write_json(self.source / name, {})
        (self.source / 'worker.js').write_text('original\n')
        self.save(self.source, 'initial', 'main')
        self.other = self.root / 'other'
        self.git(self.root, 'clone', '--branch', 'main', str(self.remote), str(self.other))
        self.identity(self.other)
        self.repository = PublicationRepository(self.source, 'film')
        self.checkpoints = []
        self.deployments = []

    def git(self, folder, *args):
        result = subprocess.run(['git', '-C', str(folder), *args], capture_output=True, text=True)
        if result.returncode:
            raise AssertionError(result.stderr)
        return result.stdout.strip()

    def identity(self, folder):
        self.git(folder, 'config', 'user.name', 'Publication test')
        self.git(folder, 'config', 'user.email', 'publication@example.test')
        self.git(folder, 'config', 'commit.gpgsign', 'false')

    def save(self, folder, message, branch):
        self.git(folder, 'add', '--all')
        self.git(folder, 'commit', '-m', message)
        self.git(folder, 'push', 'origin', f'HEAD:{branch}')

    def main_update(self):
        write_json(self.other / 'release-assets.json', {'620': {'id': 620}})
        (self.other / 'worker.js').write_text('current application\n')
        self.save(self.other, 'new chapter and application', 'main')

    def build(self, folder):
        (folder / 'index.html').write_text(json.dumps({
            'film': read_json(folder / 'film-assets.json'),
            'old': read_json(folder / 'release-assets.json'),
            'worker': (folder / 'worker.js').read_text(),
        }, sort_keys=True))

    def deploy(self, folder, sha):
        self.deployments.append((sha, read_json(folder / 'index.html')))
        self.assertEqual(self.git(folder, 'rev-parse', 'HEAD'), sha)
        self.assertEqual(self.git(folder, 'status', '--porcelain'), '')
        return {'worker_version_id': 'test-version'}

    def publish(self, chapter, **options):
        return publish_revision(self.repository, chapter, {'id': chapter}, {'chapter': chapter},
                                options.pop('build', self.build), options.pop('deploy', self.deploy),
                                lambda entry: None, self.checkpoints.append, **options)

    def test_stale_checkout_preserves_current_main_and_previous_film(self):
        self.publish(500)
        self.main_update()
        result = self.publish(501)
        deployed = self.deployments[-1][1]
        self.assertEqual(set(deployed['film']), {'500', '501'})
        self.assertEqual(deployed['old'], {'620': {'id': 620}})
        self.assertEqual(deployed['worker'], 'current application\n')
        self.assertEqual((self.source / 'worker.js').read_text(), 'original\n')
        self.assertEqual(self.checkpoints[-1]['deployed_sha'], result['commit_sha'])
        self.assertEqual(self.git(self.source, 'status', '--porcelain'), '')

    def test_generated_html_conflict_is_rebuilt_from_merged_sources(self):
        (self.source / 'public').mkdir()
        (self.source / 'public/index.html').write_text('base html\n')
        self.save(self.source, 'base html', 'main')
        self.git(self.other, 'pull', 'origin', 'main')
        def build(folder):
            self.build(folder)
            (folder / 'public/index.html').write_text((folder / 'index.html').read_text())
        self.publish(500, build=build)
        (self.other / 'public/index.html').write_text('main html\n')
        self.main_update()
        self.publish(501, build=build)
        self.assertIn('620', self.deployments[-1][1]['old'])
        self.assertEqual(set(self.deployments[-1][1]['film']), {'500', '501'})

    def test_dirty_source_stops_before_deployment(self):
        (self.source / 'worker.js').write_text('unsaved')
        with self.assertRaises(PublicationError):
            self.publish(500)
        self.assertEqual(self.deployments, [])

    def test_conflict_stops_without_changing_remote_branch(self):
        self.git(self.other, 'checkout', '-b', 'film')
        (self.other / 'worker.js').write_text('branch version\n')
        self.save(self.other, 'branch change', 'film')
        before = self.git(self.other, 'rev-parse', 'HEAD')
        self.git(self.other, 'checkout', 'main')
        self.main_update()
        with self.assertRaises(PublicationError):
            self.publish(500)
        self.assertEqual(self.deployments, [])
        self.assertEqual(self.git(self.remote, 'rev-parse', 'film'), before)

    def test_main_change_during_build_retries(self):
        calls = []
        def build(folder):
            self.build(folder)
            if not calls:
                self.main_update()
            calls.append(True)
        result = self.publish(500, build=build)
        self.assertEqual(result['attempt'], 2)
        self.assertIn('620', self.deployments[-1][1]['old'])

    def test_main_change_during_deploy_reconciles_before_success(self):
        def deploy(folder, sha):
            result = self.deploy(folder, sha)
            if len(self.deployments) == 1:
                self.main_update()
            return result
        result = self.publish(500, deploy=deploy)
        self.assertEqual(result['attempt'], 2)
        self.assertEqual(len(self.deployments), 2)
        self.assertIn('620', self.deployments[-1][1]['old'])
        self.assertEqual(self.checkpoints[-1]['stage'], 'published')

    def test_concurrent_branch_update_is_preserved(self):
        self.publish(499)
        calls = []
        def build(folder):
            self.build(folder)
            if not calls:
                self.git(self.other, 'fetch', 'origin')
                self.git(self.other, 'checkout', '-b', 'film', 'origin/film')
                manifest = read_json(self.other / 'film-assets.json')
                manifest['502'] = {'id': 502}
                write_json(self.other / 'film-assets.json', manifest)
                self.save(self.other, 'concurrent chapter', 'film')
            calls.append(True)
        result = self.publish(500, build=build)
        self.assertEqual(result['attempt'], 2)
        self.assertEqual(set(self.deployments[-1][1]['film']), {'499', '500', '502'})

    def test_catalogue_tampering_blocks_push(self):
        def build(folder):
            self.build(folder)
            write_json(folder / 'release-assets.json', {'bad': True})
        with self.assertRaises(PublicationError):
            self.publish(500, build=build)
        self.assertEqual(self.deployments, [])
        self.assertIsNone(self.repository.snapshot().branch_sha)

    def test_dry_run_does_not_push_or_deploy_and_cleans_worktree(self):
        self.publish(500, dry_run=True)
        self.assertIsNone(self.repository.snapshot().branch_sha)
        self.assertEqual(self.deployments, [])
        self.assertEqual(self.checkpoints[-1]['stage'], 'dry-run-complete')
        self.assertEqual(len(list(self.root.glob('film-publication-*'))), 0)

    def test_repeated_publication_is_idempotent(self):
        first = self.publish(500)
        second = self.publish(500)
        self.assertEqual(first['commit_sha'], second['commit_sha'])

    def test_failed_verification_never_marks_published(self):
        def fail(entry):
            raise PublicationError('Range mismatch')
        with self.assertRaises(PublicationError):
            publish_revision(self.repository, 500, {'id': 500}, {}, self.build,
                             self.deploy, fail, self.checkpoints.append)
        self.assertNotEqual(self.checkpoints[-1]['stage'], 'published')


if __name__ == '__main__':
    unittest.main()
