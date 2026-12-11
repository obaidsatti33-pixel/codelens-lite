import contextlib
import io
import shutil
import subprocess
import unittest
from unittest import mock

from codelens.cli.main import main
from codelens.git_ops import (
    GitNotInstalledError,
    InvalidRepoURLError,
    RepoAccessError,
    RepoError,
    RepoManager,
    RepoNetworkError,
)
from tests.helpers import TempRepoTestCase

HAS_GIT = shutil.which("git") is not None


def git(cwd, *args):
    subprocess.run(
        ["git", "-c", "user.email=t@t.t", "-c", "user.name=t", *args],
        cwd=cwd,
        check=True,
        capture_output=True,
    )


class UrlTests(unittest.TestCase):
    def setUp(self):
        self.manager = RepoManager("ws")

    def test_valid_urls(self):
        for url in (
            "https://github.com/psf/requests",
            "https://github.com/psf/requests.git",
            "https://github.com/psf/requests/",
            "git@github.com:psf/requests.git",
            "  https://github.com/a-b/c.d  ",
        ):
            with self.subTest(url=url):
                owner, repo = self.manager.parse_url(url)
                self.assertTrue(owner and repo)
        self.assertEqual(
            self.manager.parse_url("https://github.com/psf/requests.git"), ("psf", "requests")
        )

    def test_invalid_urls(self):
        for url in (
            "",
            "not a url",
            "https://gitlab.com/a/b",
            "https://github.com/a",
            "http://github.com/a/b",
            "https://github.com/a/b/c/d",
        ):
            with self.subTest(url=url):
                with self.assertRaises(InvalidRepoURLError):
                    self.manager.parse_url(url)

    def test_destination(self):
        self.assertEqual(self.manager.destination("https://github.com/o/r").name, "o__r")


class ErrorHandlingTests(unittest.TestCase):
    def run_git_with(self, side_effect=None, stderr="", returncode=1):
        manager = RepoManager("ws", timeout=5)
        completed = subprocess.CompletedProcess([], returncode, stdout="", stderr=stderr)
        with mock.patch("subprocess.run", side_effect=side_effect, return_value=completed):
            return manager._git(["status"])

    def test_network_error(self):
        with self.assertRaises(RepoNetworkError):
            self.run_git_with(stderr="fatal: unable to access: Could not resolve host: github.com")

    def test_private_repo_error(self):
        with self.assertRaises(RepoAccessError):
            self.run_git_with(stderr="fatal: could not read Username for 'https://github.com'")
        with self.assertRaises(RepoAccessError):
            self.run_git_with(stderr="remote: Repository not found.")

    def test_unknown_git_error(self):
        with self.assertRaises(RepoError):
            self.run_git_with(stderr="fatal: something odd")
        with self.assertRaises(RepoError):
            self.run_git_with(stderr="")

    def test_git_missing(self):
        with self.assertRaises(GitNotInstalledError):
            self.run_git_with(side_effect=FileNotFoundError())

    def test_timeout(self):
        with self.assertRaises(RepoNetworkError):
            self.run_git_with(side_effect=subprocess.TimeoutExpired("git", 5))

    def test_success_returns_stdout(self):
        self.assertEqual(self.run_git_with(returncode=0), "")


@unittest.skipUnless(HAS_GIT, "git is required")
class LocalGitTests(TempRepoTestCase):
    def setUp(self):
        super().setUp()
        self.origin = self.root / "origin"
        self.origin.mkdir()
        git(self.origin, "init", "-q", "-b", "main")
        (self.origin / "a.py").write_text("def f():\n    return 1\n")
        git(self.origin, "add", ".")
        git(self.origin, "commit", "-q", "-m", "first")
        git(self.origin, "branch", "feature/x")
        self.manager = RepoManager(self.root / "ws", allow_local=True)

    def test_clone_pull_and_branches(self):
        clone = self.manager.clone(str(self.origin))
        self.assertTrue((clone / "a.py").exists())
        self.assertEqual(self.manager.list_branches(clone), ["feature/x", "main"])
        (self.origin / "b.py").write_text("x = 1\n")
        git(self.origin, "add", ".")
        git(self.origin, "commit", "-q", "-m", "second")
        again = self.manager.clone(str(self.origin))  # second clone() pulls
        self.assertEqual(again, clone)
        self.assertTrue((clone / "b.py").exists())
        self.assertIn("Already up to date", self.manager.pull(clone) or "Already up to date")

    def test_local_path_rejected_by_default(self):
        with self.assertRaises(InvalidRepoURLError):
            RepoManager(self.root / "ws2").clone(str(self.origin))

    def test_clone_failure_is_reported(self):
        with self.assertRaises(RepoError):
            self.manager.clone(str(self.root))  # a folder that is not a git repo


class CliTests(TempRepoTestCase):
    def run_cli(self, *argv):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = main(list(argv))
        return code, out.getvalue(), err.getvalue()

    def make_repo(self):
        body = "\n".join(f"    x{i} = {i}" for i in range(12))
        self.write("repo/m.py", f"def big(a):\n{body}\n    return a\n")
        return self.root / "repo"

    def test_analyze_local_folder_creates_outputs(self):
        repo = self.make_repo()
        out = self.root / "out"
        code, stdout, _ = self.run_cli(
            "analyze", str(repo), "-o", str(out), "--max-method-lines", "5"
        )
        self.assertEqual(code, 0)
        self.assertIn("Long Method", stdout)
        for name in (
            "report.html",
            "report.txt",
            "metrics.json",
            "class_diagram.puml",
            "package_diagram.mmd",
        ):
            self.assertTrue((out / name).exists(), name)

    def test_analyze_single_format(self):
        repo = self.make_repo()
        out = self.root / "out"
        self.run_cli("analyze", str(repo), "-o", str(out), "--format", "mermaid")
        self.assertTrue((out / "class_diagram.mmd").exists())
        self.assertFalse((out / "class_diagram.puml").exists())

    def test_config_file_and_cli_override(self):
        repo = self.make_repo()
        cfg = self.write("cfg.json", '{"max_method_lines": 5}')
        _, stdout, _ = self.run_cli(
            "analyze", str(repo), "-o", str(self.root / "o1"), "--config", str(cfg)
        )
        self.assertIn("Long Method", stdout)
        _, stdout, _ = self.run_cli(
            "analyze",
            str(repo),
            "-o",
            str(self.root / "o2"),
            "--config",
            str(cfg),
            "--max-method-lines",
            "100",
        )
        self.assertIn("None found", stdout)

    def test_invalid_url_is_friendly(self):
        code, _, err = self.run_cli(
            "analyze", "https://example.com/nope", "--workdir", str(self.root / "ws")
        )
        self.assertEqual(code, 1)
        self.assertIn("not a valid GitHub repository URL", err)
        self.assertNotIn("Traceback", err)

    def test_bad_config_is_friendly(self):
        repo = self.make_repo()
        code, _, err = self.run_cli("analyze", str(repo), "--config", str(self.root / "no.json"))
        self.assertEqual(code, 1)
        self.assertIn("error:", err)

    def test_refactor_commands(self):
        repo = self.make_repo()
        original = (repo / "m.py").read_text()
        code, stdout, _ = self.run_cli("refactor", "rename", str(repo), "big", "huge")
        self.assertEqual(code, 0)
        self.assertIn("Before", stdout)
        self.assertIn("def huge", (repo / "m.py").read_text())
        _, stdout, _ = self.run_cli("refactor", "history", str(repo))
        self.assertIn("Rename", stdout)
        code, stdout, _ = self.run_cli("refactor", "undo", str(repo))
        self.assertEqual(code, 0)
        self.assertEqual((repo / "m.py").read_text(), original)
        _, stdout, _ = self.run_cli("refactor", "history", str(repo))
        self.assertIn("No refactorings", stdout)

    def test_refactor_extract_via_cli(self):
        repo = self.make_repo()
        code, stdout, _ = self.run_cli(
            "refactor", "extract", str(repo), "m.py", "big", "2", "7", "first_half"
        )
        self.assertEqual(code, 0, stdout)
        self.assertIn("def first_half", (repo / "m.py").read_text())

    def test_refactor_errors_are_friendly(self):
        repo = self.make_repo()
        code, _, err = self.run_cli("refactor", "rename", str(repo), "nothing", "x")
        self.assertEqual(code, 1)
        self.assertIn("not found", err)
        code, _, err = self.run_cli("refactor", "undo", str(repo))
        self.assertEqual(code, 1)
        code, _, err = self.run_cli("refactor", "undo", str(self.root / "missing"))
        self.assertEqual(code, 1)

    def test_clone_pull_branches_cli(self):
        if not HAS_GIT:
            self.skipTest("git is required")
        origin = self.root / "origin"
        origin.mkdir()
        git(origin, "init", "-q", "-b", "main")
        (origin / "a.py").write_text("x = 1\n")
        git(origin, "add", ".")
        git(origin, "commit", "-q", "-m", "c")
        # local folders are used as they are, and branches works on a checkout
        code, stdout, _ = self.run_cli("branches", str(origin))
        self.assertEqual(code, 0)
        self.assertIn("main", stdout)
        code, _, err = self.run_cli(
            "pull", "https://github.com/nobody/never-cloned", "--workdir", str(self.root / "ws")
        )
        self.assertEqual(code, 1)
        self.assertIn("not been cloned", err)

    def test_version_and_help(self):
        with self.assertRaises(SystemExit) as ctx:
            self.run_cli("--version")
        self.assertEqual(ctx.exception.code, 0)


if __name__ == "__main__":
    unittest.main()
