"""Python source parser built on the standard ``ast`` module."""

from __future__ import annotations

import ast
import logging
import os
from pathlib import Path
from typing import Iterable, Iterator, List, Optional, Set, Union

from codelens.parser.base import CodeParser
from codelens.parser.models import (
    ClassModel,
    ImportInfo,
    MethodModel,
    ModuleModel,
    ProjectModel,
)

LOG = logging.getLogger(__name__)

IGNORED_DIRS = {
    "__pycache__",
    "node_modules",
    "venv",
    "env",
    "build",
    "dist",
    "site-packages",
    "codelens_output",
    "codelens_workspace",
}

FunctionNode = Union[ast.FunctionDef, ast.AsyncFunctionDef]


class PythonParser(CodeParser):
    """Builds a :class:`ProjectModel` from ``.py`` files."""

    language = "python"
    extensions = (".py",)

    def parse_project(self, root: Union[str, Path]) -> ProjectModel:
        """Parse all Python files below ``root``.

        A file that cannot be read or has a syntax error is logged, recorded
        in ``project.skipped`` and skipped; it never aborts the run.
        """
        root_path = Path(root).resolve()
        project = ProjectModel(root=root_path)
        for file_path in self._iter_files(root_path):
            rel = file_path.relative_to(root_path).as_posix()
            try:
                source = file_path.read_text(encoding="utf-8", errors="replace")
                project.modules.append(self.parse_source(source, rel))
            except (SyntaxError, ValueError, RecursionError, OSError) as exc:
                LOG.warning("Skipping %s: %s", rel, exc)
                project.skipped.append((rel, f"{type(exc).__name__}: {exc}"))
        return project

    def parse_source(self, source: str, rel_path: str) -> ModuleModel:
        """Parse one file. Raises ``SyntaxError`` if the code is invalid."""
        tree = ast.parse(source, filename=rel_path)
        name, is_package = self._module_name(rel_path)
        lines = source.splitlines()
        module = ModuleModel(
            name=name,
            path=rel_path,
            is_package=is_package,
            total_lines=len(lines),
            loc=sum(1 for ln in lines if ln.strip() and not ln.strip().startswith("#")),
            lines=lines,
        )
        module.imports = self._collect_imports(tree, module)
        module.classes = list(self._collect_classes(tree.body, name))
        module.functions = [
            self._build_method(node, node.name, name, is_method=False)
            for node in tree.body
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
        ]
        return module

    # ------------------------------------------------------------------ files
    @staticmethod
    def _iter_files(root: Path) -> Iterator[Path]:
        for dirpath, dirnames, filenames in os.walk(root):
            dirnames[:] = sorted(
                d for d in dirnames if d not in IGNORED_DIRS and not d.startswith(".")
            )
            for filename in sorted(filenames):
                if filename.endswith(".py"):
                    yield Path(dirpath) / filename

    @staticmethod
    def _module_name(rel_path: str):
        parts = rel_path[: -len(".py")].split("/")
        is_package = parts[-1] == "__init__"
        if is_package:
            parts = parts[:-1]
        return (".".join(parts) or "__init__"), is_package

    # ---------------------------------------------------------------- imports
    def _collect_imports(self, tree: ast.AST, module: ModuleModel) -> List[ImportInfo]:
        imports: List[ImportInfo] = []
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    imports.append(ImportInfo(alias.name, [], node.lineno))
            elif isinstance(node, ast.ImportFrom):
                target = self._resolve_from(node, module)
                if target:
                    names = [a.name for a in node.names if a.name != "*"]
                    imports.append(ImportInfo(target, names, node.lineno))
        imports.sort(key=lambda imp: imp.lineno)
        return imports

    @staticmethod
    def _resolve_from(node: ast.ImportFrom, module: ModuleModel) -> str:
        if node.level == 0:
            return node.module or ""
        parts = module.name.split(".")
        package = parts if module.is_package else parts[:-1]
        keep = len(package) - (node.level - 1)
        base = package[: max(keep, 0)]
        if node.module:
            base = base + node.module.split(".")
        return ".".join(base)

    # ---------------------------------------------------------------- classes
    def _collect_classes(
        self, body: Iterable[ast.stmt], module_name: str, prefix: str = ""
    ) -> Iterator[ClassModel]:
        for node in body:
            if isinstance(node, ast.ClassDef):
                qualname = prefix + node.name
                yield self._build_class(node, qualname, module_name)
                yield from self._collect_classes(node.body, module_name, qualname + ".")

    def _build_class(
        self, node: ast.ClassDef, qualname: str, module_name: str
    ) -> ClassModel:
        methods = [
            self._build_method(item, f"{qualname}.{item.name}", module_name, True)
            for item in node.body
            if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef))
        ]
        attributes: List[str] = []
        references: Set[str] = set()
        for item in node.body:
            self._scan_class_level(item, attributes, references)
        for item in node.body:
            if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef)):
                self._scan_method(item, attributes, references)
        return ClassModel(
            name=qualname,
            module=module_name,
            lineno=node.lineno,
            end_lineno=node.end_lineno or node.lineno,
            bases=[ast.unparse(b) for b in node.bases],
            attributes=list(dict.fromkeys(attributes)),
            methods=methods,
            references=references,
        )

    @staticmethod
    def _build_method(
        node: FunctionNode, qualname: str, module_name: str, is_method: bool
    ) -> MethodModel:
        args = node.args
        params = [a.arg for a in args.posonlyargs + args.args]
        if args.vararg:
            params.append("*" + args.vararg.arg)
        params += [a.arg for a in args.kwonlyargs]
        if args.kwarg:
            params.append("**" + args.kwarg.arg)
        return MethodModel(
            name=node.name,
            qualname=qualname,
            module=module_name,
            lineno=node.lineno,
            end_lineno=node.end_lineno or node.lineno,
            params=params,
            is_method=is_method,
            ast_node=node,
        )

    @staticmethod
    def _type_names(node: Optional[ast.AST]) -> Set[str]:
        """Names usable as a type reference inside an annotation or call."""
        found: Set[str] = set()
        if node is None:
            return found
        for sub in ast.walk(node):
            if isinstance(sub, ast.Name):
                found.add(sub.id)
            elif isinstance(sub, ast.Attribute):
                found.add(sub.attr)
            elif isinstance(sub, ast.Constant) and isinstance(sub.value, str):
                found.add(sub.value.strip("'\" "))
        return found

    @staticmethod
    def _called_name(value: Optional[ast.AST]) -> Set[str]:
        if isinstance(value, ast.Call):
            func = value.func
            if isinstance(func, ast.Name):
                return {func.id}
            if isinstance(func, ast.Attribute):
                return {func.attr}
        return set()

    def _scan_class_level(
        self, item: ast.stmt, attributes: List[str], references: Set[str]
    ) -> None:
        if isinstance(item, ast.Assign):
            for target in item.targets:
                if isinstance(target, ast.Name):
                    attributes.append(target.id)
            references |= self._called_name(item.value)
        elif isinstance(item, ast.AnnAssign) and isinstance(item.target, ast.Name):
            attributes.append(item.target.id)
            references |= self._type_names(item.annotation)
            references |= self._called_name(item.value)

    def _scan_method(
        self, func: FunctionNode, attributes: List[str], references: Set[str]
    ) -> None:
        all_args = func.args.posonlyargs + func.args.args
        self_name = all_args[0].arg if all_args else "self"
        if func.name == "__init__":
            for arg in all_args[1:] + func.args.kwonlyargs:
                references |= self._type_names(arg.annotation)
        for sub in ast.walk(func):
            targets: List[ast.expr] = []
            value: Optional[ast.AST] = None
            if isinstance(sub, ast.Assign):
                targets, value = list(sub.targets), sub.value
            elif isinstance(sub, ast.AnnAssign):
                targets, value = [sub.target], sub.value
                references |= self._type_names(sub.annotation)
            else:
                continue
            for target in targets:
                if (
                    isinstance(target, ast.Attribute)
                    and isinstance(target.value, ast.Name)
                    and target.value.id == self_name
                ):
                    attributes.append(target.attr)
                    references |= self._called_name(value)
