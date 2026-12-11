"""Git operations: clone, pull, list branches, with friendly errors."""

from __future__ import annotations

import logging
import os
import re
import subprocess
from pathlib import Path
from typing import List, Optional, Tuple, Union

LOG = logging.getLogger(__name__)

_HTTPS = re.compile(r"^https://github\.com/([\w.-]+)/([\w.-]+?)(?:\.git)?/?$")
_SSH = re.compile(r"^git@github\.com:([\w.-]+)/([\w.-]+?)(?:\.git)?$")

_NETWORK_HINTS = (
    "could not resolve host",
    "unable to access",
    "network is unreachable",
    "connection timed out",
    "connection refused",
    "failed to connect",
    "early eof",
    "the remote end hung up",
)
_ACCESS_HINTS = (
    "authentication failed",
    "terminal prompts disabled",
    "could not read username",
    "repository not found",
    "permission denied",
    "access denied",
)


class RepoError(Exception):
    """Base class for repository errors."""


class InvalidRepoURLError(RepoError):
    """The URL is not a GitHub repository URL."""


class RepoAccessError(RepoError):
    """The repository is private or does not exist."""


class RepoNetworkError(RepoError):
    """The network is down, slow or the host is unreachable."""


class GitNotInstalledError(RepoError):
    """The ``git`` executable is missing."""


class RepoManager:
    """Clones GitHub repositories into a workspace and keeps them up to date."""

    def __init__(
        self,
        workspace: Union[str, Path] = "codelens_workspace",
        timeout: int = 180,
        allow_local: bool = False,
    ) -> None:
        self.workspace = Path(workspace)
        self.timeout = timeout
        self.allow_local = allow_local

    # ------------------------------------------------------------------- URL
    def parse_url(self, url: str) -> Tuple[str, str]:
        """Return ``(owner, repo)`` for a GitHub URL or raise ``InvalidRepoURLError``."""
        text = url.strip()
        for pattern in (_HTTPS, _SSH):
            match = pattern.match(text)
            if match:
                return match.group(1), match.group(2)
        if self.allow_local and Path(text).is_dir():
            return "local", Path(text).resolve().name
        raise InvalidRepoURLError(
            f"'{url}' is not a valid GitHub repository URL "
            "(expected https://github.com/<owner>/<repo>)"
        )

    def destination(self, url: str) -> Path:
        """Folder where ``url`` is (or will be) cloned."""
        owner, repo = self.parse_url(url)
        return self.workspace / f"{owner}__{repo}"

    # ------------------------------------------------------------------- git
    def _git(self, args: List[str], cwd: Optional[Path] = None) -> str:
        env = dict(os.environ, GIT_TERMINAL_PROMPT="0", LC_ALL="C")
        try:
            proc = subprocess.run(
                ["git"] + args,
                cwd=cwd,
                env=env,
                capture_output=True,
                text=True,
                timeout=self.timeout,
                check=False,
            )
        except FileNotFoundError as exc:
            raise GitNotInstalledError("git is not installed or not on PATH") from exc
        except subprocess.TimeoutExpired as exc:
            raise RepoNetworkError(
                f"git timed out after {self.timeout}s; check your connection"
            ) from exc
        if proc.returncode != 0:
            raise self._classify(proc.stderr)
        return proc.stdout

    @staticmethod
    def _classify(stderr: str) -> RepoError:
        text = stderr.lower()
        message = stderr.strip().splitlines()[-1] if stderr.strip() else "git failed"
        if any(hint in text for hint in _ACCESS_HINTS):
            return RepoAccessError(
                "Repository not found or it is private. Private repositories "
                f"need credentials. ({message})"
            )
        if any(hint in text for hint in _NETWORK_HINTS):
            return RepoNetworkError(f"Network problem while talking to GitHub. ({message})")
        return RepoError(message)

    # ------------------------------------------------------------ operations
    def clone(self, url: str) -> Path:
        """Clone ``url``; if it is already cloned, pull instead."""
        target = self.destination(url)
        if (target / ".git").is_dir():
            LOG.info("Already cloned, pulling %s", target)
            self.pull(target)
            return target
        self.workspace.mkdir(parents=True, exist_ok=True)
        source = url.strip()
        if _HTTPS.match(source) and not source.endswith(".git"):
            source = source.rstrip("/") + ".git"
        self._git(["clone", "--quiet", source, str(target)])
        return target

    def pull(self, repo_path: Union[str, Path]) -> str:
        """Fast-forward the repository and return git's output."""
        return self._git(["pull", "--ff-only"], cwd=Path(repo_path)).strip()

    def list_branches(self, repo_path: Union[str, Path]) -> List[str]:
        """Names of all local and remote branches, without duplicates."""
        out = self._git(
            [
                "for-each-ref",
                "--format=%(refname:short)",
                "refs/heads",
                "refs/remotes",
            ],
            cwd=Path(repo_path),
        )
        names: List[str] = []
        for raw in out.splitlines():
            name = raw.strip()
            if name in ("", "origin") or name.endswith("/HEAD"):
                continue
            name = name.split("/", 1)[1] if name.startswith("origin/") else name
            if name not in names:
                names.append(name)
        return sorted(names)
