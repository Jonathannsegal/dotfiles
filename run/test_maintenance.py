import pathlib
import subprocess
import unittest


class MaintenanceTests(unittest.TestCase):
    def run_update(self, fail_command='', *options):
        script = r'''
source "$1"
fail_command="$2"
bash() { echo 'sync local tap'; }
brew() {
  echo "brew $*"
  echo "cleanup controls: ${HOMEBREW_NO_INSTALL_CLEANUP:-unset} ${HOMEBREW_NO_AUTOREMOVE:-unset}"
  [[ "$1" != "$fail_command" ]]
}
mas() { echo 'mas update'; }
npm() { echo "npm $*"; [[ "$1" != "$fail_command" ]]; }
pipx() { echo 'pipx update'; }
code() { echo "code $*"; }
softwareupdate() { echo 'system update check'; }
jq() { echo 'Research/Python'; }
check() { echo "health $*"; }
shift 2
update "$@"
'''
        return subprocess.run(
            ['bash', '-c', script, '--', str(pathlib.Path(__file__).with_name('maintain.sh')), fail_command, *options],
            capture_output=True, text=True, check=False)

    def test_success_updates_profiles_and_refreshes_without_dumping_inventory(self):
        result = self.run_update()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('code --profile Research/Python --update-extensions', result.stdout)
        self.assertIn('health --refresh', result.stdout)
        self.assertLess(result.stdout.index('npm install --global npm@latest'),
                        result.stdout.index('npm update --global'))
        self.assertNotIn('bundle dump', result.stdout)

    def test_failed_cleanup_still_refreshes_and_returns_failure(self):
        result = self.run_update('cleanup')
        self.assertEqual(result.returncode, 1)
        self.assertIn('health --refresh', result.stdout)
        self.assertIn('1 update step(s) need attention', result.stderr)

    def test_failed_catalog_refresh_stops_before_upgrading(self):
        result = self.run_update('update')
        self.assertEqual(result.returncode, 1)
        self.assertNotIn('brew upgrade', result.stdout)

    def test_failed_npm_refresh_skips_dependent_tools_but_checks_health(self):
        result = self.run_update('install')
        self.assertEqual(result.returncode, 1)
        self.assertNotIn('npm update --global', result.stdout)
        self.assertIn('pipx update', result.stdout)
        self.assertIn('health --refresh', result.stdout)

    def test_updates_do_not_force_self_updating_casks(self):
        for options in ((), ('--no-cleanup',)):
            with self.subTest(options=options):
                result = self.run_update('', *options)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertIn('brew upgrade --yes --no-quit', result.stdout)
                self.assertNotIn('--greedy', result.stdout)
                self.assertIn('Check self-updating apps', result.stdout)

    def test_no_cleanup_preserves_unused_dependencies_and_cached_versions(self):
        result = self.run_update('', '--no-cleanup')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('cleanup controls: 1 1', result.stdout)
        self.assertIn('brew upgrade --yes --no-quit', result.stdout)
        self.assertNotIn('\nbrew autoremove', result.stdout)
        self.assertNotIn('\nbrew cleanup', result.stdout)
        self.assertIn('health --refresh', result.stdout)

    def test_unknown_option_stops_before_updates(self):
        result = self.run_update('', '--unknown')
        self.assertEqual(result.returncode, 1)
        self.assertIn('Unknown update option', result.stderr)
        self.assertNotIn('brew update', result.stdout)


if __name__ == '__main__':
    unittest.main()
