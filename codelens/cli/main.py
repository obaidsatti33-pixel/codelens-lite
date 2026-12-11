"""Command-line interface: ``codelens <command> ...``."""

from __future__ import annotations

import argparse
import logging
import sys
from pathlib import Path
from typing import List, Optional

from codelens import __version__
from codelens.analyzer import analyze_project
from codelens.config import Config, ConfigError
from codelens.git_ops import InvalidRepoURLError, RepoError, RepoManager
from codelens.parser import ParserFactory
from codelens.refactor import (
    ExtractMethodRefactoring,
    MetricsComparison,
    Refactorer,
    RefactoringError,
    RenameRefactoring,
)
from codelens.report import text_report, write_reports
from codelens.uml import DiagramGenerator

THRESHOLD_OPTIONS = [
    ("--max-method-lines", "max_method_lines", "Long Method: max lines"),
    ("--max-complexity", "max_complexity", "Long Method: max cyclomatic complexity"),
    ("--max-class-methods", "max_class_methods", "God Class: max methods"),
    ("--max-class-loc", "max_class_loc", "God Class: max lines"),
    ("--max-imports", "max_imports", "High Coupling: max imported modules"),
    ("--duplicate-min-lines", "duplicate_min_lines", "Duplicate Code: block size"),
]


def _threshold_parent() -> argparse.ArgumentParser:
    parent = argparse.ArgumentParser(add_help=False)
    group = parent.add_argument_group("smell thresholds (override the config file)")
    group.add_argument("--config", help="JSON file with thresholds")
    for flag, dest, text in THRESHOLD_OPTIONS:
        group.add_argument(flag, dest=dest, type=int, help=text)
    return parent


def build_parser() -> argparse.ArgumentParser:
    """Create the argument parser."""
    parser = argparse.ArgumentParser(
        prog="codelens",
        description="CodeLens Lite: analyze a GitHub repository, recover UML, "
        "find code smells and apply refactorings.",
    )
    parser.add_argument("--version", action="version", version=__version__)
    parser.add_argument("-v", "--verbose", action="store_true", help="show log messages")
    sub = parser.add_subparsers(dest="command", required=True)
    thresholds = _threshold_parent()

    analyze = sub.add_parser("analyze", parents=[thresholds], help="full analysis")
    analyze.add_argument("source", help="GitHub URL or local folder")
    analyze.add_argument("-o", "--output", help="output folder (default codelens_output/<repo>)")
    analyze.add_argument("--workdir", default="codelens_workspace", help="clone folder")
    analyze.add_argument(
        "--format",
        choices=["plantuml", "mermaid", "both"],
        default="both",
        help="diagram syntax",
    )
    analyze.add_argument("--language", default="python")

    for name, text in (
        ("clone", "clone (or update) a repository"),
        ("pull", "pull updates"),
        ("branches", "list branches"),
    ):
        cmd = sub.add_parser(name, help=text)
        cmd.add_argument("target", help="GitHub URL or path to a cloned repo")
        cmd.add_argument("--workdir", default="codelens_workspace")

    refactor = sub.add_parser("refactor", help="apply or undo refactorings")
    rsub = refactor.add_subparsers(dest="action", required=True)
    rename = rsub.add_parser("rename", parents=[thresholds], help="rename an identifier")
    rename.add_argument("repo")
    rename.add_argument("old_name")
    rename.add_argument("new_name")
    rename.add_argument("--file", help="limit the rename to one file")
    extract = rsub.add_parser("extract", parents=[thresholds], help="extract a method")
    extract.add_argument("repo")
    extract.add_argument("file", help="file inside the repo")
    extract.add_argument("function", help="function or Class.method")
    extract.add_argument("start", type=int, help="first line of the block")
    extract.add_argument("end", type=int, help="last line of the block")
    extract.add_argument("new_name")
    for name, text in (("undo", "undo the last refactoring"), ("history", "list undoable")):
        cmd = rsub.add_parser(name, help=text)
        cmd.add_argument("repo")
    return parser


def _load_config(args: argparse.Namespace) -> Config:
    config = Config.from_file(args.config) if getattr(args, "config", None) else Config()
    overrides = {dest: getattr(args, dest, None) for _, dest, _ in THRESHOLD_OPTIONS}
    return config.with_overrides(**overrides)


def _resolve_repo(target: str, workdir: str, clone: bool = True) -> Path:
    """Local folders are used as-is; GitHub URLs are cloned (or pulled)."""
    if Path(target).is_dir():
        return Path(target).resolve()
    manager = RepoManager(workdir)
    if clone:
        print(f"Cloning {target} ...")
        return manager.clone(target)
    dest = manager.destination(target)
    if not (dest / ".git").is_dir():
        raise InvalidRepoURLError(f"{target} has not been cloned yet; run 'clone' first")
    return dest


def cmd_analyze(args: argparse.Namespace) -> int:
    """analyze: parse, measure, detect smells, draw diagrams, write report."""
    config = _load_config(args)
    repo = _resolve_repo(args.source, args.workdir)
    parser = ParserFactory.create(args.language)
    project = parser.parse_project(repo)
    result = analyze_project(project, config)
    out_dir = Path(args.output) if args.output else Path("codelens_output") / repo.name
    formats = ["plantuml", "mermaid"] if args.format == "both" else [args.format]
    diagrams = DiagramGenerator(formats).generate(project, out_dir)
    write_reports(result, out_dir, diagrams, title=f"CodeLens Lite: {repo.name}")
    print(text_report(result, diagrams, title=f"CodeLens Lite: {repo.name}"))
    print(f"Report written to {out_dir.resolve()}")
    return 0


def cmd_clone(args: argparse.Namespace) -> int:
    """clone: clone or update a repository."""
    print(f"Ready: {RepoManager(args.workdir).clone(args.target)}")
    return 0


def cmd_pull(args: argparse.Namespace) -> int:
    """pull: fast-forward a cloned repository."""
    repo = _resolve_repo(args.target, args.workdir, clone=False)
    print(RepoManager(args.workdir).pull(repo) or "Already up to date.")
    return 0


def cmd_branches(args: argparse.Namespace) -> int:
    """branches: list branches of a cloned repository."""
    repo = _resolve_repo(args.target, args.workdir, clone=False)
    for name in RepoManager(args.workdir).list_branches(repo):
        print(name)
    return 0


def _print_comparison(comparison: MetricsComparison) -> None:
    print(comparison.description)
    print(f"{'Metric':<22}{'Before':>10}{'After':>10}{'Change':>10}")
    for label, before, after, delta in comparison.rows():
        print(f"{label:<22}{before:>10}{after:>10}{delta:>+10}")


def cmd_refactor(args: argparse.Namespace) -> int:
    """refactor: rename, extract, undo, history."""
    repo = Path(args.repo).resolve()
    if not repo.is_dir():
        raise RefactoringError(f"Not a folder: {args.repo}")
    if args.action in ("undo", "history"):
        refactorer = Refactorer(repo)
        if args.action == "undo":
            print(f"Undone: {refactorer.undo_last()}")
        else:
            entries = refactorer.history()
            for number, text in entries:
                print(f"{number:>3}  {text}")
            if not entries:
                print("No refactorings recorded.")
        return 0
    refactorer = Refactorer(repo, _load_config(args))
    if args.action == "rename":
        command = RenameRefactoring(repo, args.old_name, args.new_name, args.file)
    else:
        command = ExtractMethodRefactoring(
            repo, args.file, args.function, args.start, args.end, args.new_name
        )
    _print_comparison(refactorer.apply(command))
    print("Applied. Use 'codelens refactor undo' to revert.")
    return 0


HANDLERS = {
    "analyze": cmd_analyze,
    "clone": cmd_clone,
    "pull": cmd_pull,
    "branches": cmd_branches,
    "refactor": cmd_refactor,
}


def main(argv: Optional[List[str]] = None) -> int:
    """Entry point. Returns a process exit code; never prints a traceback."""
    args = build_parser().parse_args(argv)
    logging.basicConfig(
        level=logging.INFO if args.verbose else logging.WARNING,
        format="%(levelname)s: %(message)s",
    )
    try:
        return HANDLERS[args.command](args)
    except (RepoError, RefactoringError, ConfigError, ValueError, OSError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print("interrupted", file=sys.stderr)
        return 130
