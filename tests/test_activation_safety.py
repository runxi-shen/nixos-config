import contextlib
import io
import pathlib
import runpy
import shlex
import tempfile
import unittest


check = runpy.run_path(str(pathlib.Path(__file__).with_name("check-activation-safety.py")))["check"]
SAFE_BREWFILE = '''# nix-darwin's generated file
 tap "homebrew/homebrew-bundle"
 tap "homebrew/homebrew-cask"
 cask "google-chrome", trusted: true
'''


class ActivationSafetyTest(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.root = pathlib.Path(self.directory.name)
        self.brewfile = self.root / "Brewfile"
        self.brewfile.write_text(SAFE_BREWFILE)
        self.command = f"env HOMEBREW_NO_AUTO_UPDATE=1 brew bundle --file={shlex.quote(str(self.brewfile))} --no-upgrade"

    def run_check(self, command=None):
        (self.root / "activate").write_text(command or self.command)
        with contextlib.redirect_stdout(io.StringIO()):
            check(self.root)

    def test_safe_activation(self):
        self.run_check()

    def test_rejects_each_destructive_flag(self):
        for flag in ["--force-cleanup", "--cleanup", "--zap", "--force-cleanup=true"]:
            with self.subTest(flag=flag), self.assertRaisesRegex(ValueError, "destructive"):
                self.run_check(self.command + " " + flag)

    def test_rejects_implicit_gui_upgrades(self):
        with self.assertRaisesRegex(ValueError, "no-upgrade"):
            self.run_check(self.command.replace(" --no-upgrade", ""))

    def test_rejects_missing_official_cask_tap_even_without_cleanup_flag(self):
        self.brewfile.write_text(SAFE_BREWFILE.replace(' tap "homebrew/homebrew-cask"\n', ""))
        with self.assertRaisesRegex(ValueError, "homebrew/cask"):
            self.run_check()

    def test_rejects_missing_bundle_tap(self):
        self.brewfile.write_text(SAFE_BREWFILE.replace(' tap "homebrew/homebrew-bundle"\n', ""))
        with self.assertRaisesRegex(ValueError, "homebrew/bundle"):
            self.run_check()

    def test_custom_casks_require_their_tap(self):
        with self.brewfile.open("a") as file:
            file.write('cask "runxishen/openwhispr/openwhispr", trusted: true\n')
        with self.assertRaisesRegex(ValueError, "runxishen/openwhispr"):
            self.run_check()
        with self.brewfile.open("a") as file:
            file.write('tap "runxishen/homebrew-openwhispr"\n')
        self.run_check()

    def test_rejects_missing_or_ambiguous_bundle_commands(self):
        for command in ["echo no-bundle", self.command + "\n" + self.command]:
            with self.subTest(command=command), self.assertRaisesRegex(ValueError, "exactly one"):
                self.run_check(command)


if __name__ == "__main__":
    unittest.main()
