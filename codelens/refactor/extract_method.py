"""Extract Method refactoring with simple data-flow analysis."""

from __future__ import annotations

import ast
from pathlib import Path
from typing import Dict, List, Optional, Tuple, Union

from codelens.refactor.base import Refactoring, RefactoringError, read_text

FunctionNode = Union[ast.FunctionDef, ast.AsyncFunctionDef]
Event = Tuple[int, int, str, str]  # line, col, "load"/"store", name


def _statement_lists(node: ast.AST):
    """Yield every list of statements directly inside ``node``."""
    for attr in ("body", "orelse", "finalbody"):
        stmts = getattr(node, attr, None)
        if isinstance(stmts, list) and stmts and isinstance(stmts[0], ast.stmt):
            yield stmts
    for child in getattr(node, "handlers", []) + getattr(node, "cases", []):
        yield from _statement_lists(child)
    for attr in ("body", "orelse", "finalbody"):
        for stmt in getattr(node, attr, []) or []:
            if isinstance(stmt, ast.stmt) and not isinstance(
                stmt, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)
            ):
                yield from _statement_lists(stmt)


class _SafetyChecker(ast.NodeVisitor):
    """Reject blocks whose control flow cannot be moved into a new function."""

    def __init__(self) -> None:
        self.loop_depth = 0

    def _fail(self, what: str) -> None:
        raise RefactoringError(f"Cannot extract a block containing '{what}'")

    def visit_Return(self, node: ast.Return) -> None:
        self._fail("return")

    def visit_Yield(self, node: ast.Yield) -> None:
        self._fail("yield")

    def visit_YieldFrom(self, node: ast.YieldFrom) -> None:
        self._fail("yield from")

    def visit_Await(self, node: ast.Await) -> None:
        self._fail("await")

    def visit_Global(self, node: ast.Global) -> None:
        self._fail("global")

    def visit_Nonlocal(self, node: ast.Nonlocal) -> None:
        self._fail("nonlocal")

    def visit_Break(self, node: ast.Break) -> None:
        if not self.loop_depth:
            self._fail("break")

    def visit_Continue(self, node: ast.Continue) -> None:
        if not self.loop_depth:
            self._fail("continue")

    def _loop(self, node) -> None:
        self.loop_depth += 1
        for stmt in node.body:
            self.visit(stmt)
        self.loop_depth -= 1
        for stmt in node.orelse:
            self.visit(stmt)

    visit_For = visit_While = visit_AsyncFor = _loop

    def visit_FunctionDef(self, node) -> None:  # nested defs are self-contained
        return

    visit_AsyncFunctionDef = visit_ClassDef = visit_Lambda = visit_FunctionDef


def _events(func: FunctionNode) -> List[Event]:
    """Collect name events without leaking comprehension or lambda locals."""
    events: List[Event] = []

    def walk(node, local_names):
        if isinstance(node, ast.Name):
            if node.id not in local_names:
                kind = "store" if isinstance(node.ctx, ast.Store) else "load"
                events.append((node.lineno, node.col_offset, kind, node.id))
            return

        if isinstance(node, (ast.ListComp, ast.SetComp, ast.DictComp, ast.GeneratorExp)):
            scope = set(local_names)
            for generator in node.generators:
                walk(generator.iter, scope)
                scope.update(
                    item.id
                    for item in ast.walk(generator.target)
                    if isinstance(item, ast.Name) and isinstance(item.ctx, ast.Store)
                )
                for condition in generator.ifs:
                    walk(condition, scope)
            if isinstance(node, ast.DictComp):
                walk(node.key, scope)
                walk(node.value, scope)
            else:
                walk(node.elt, scope)
            return

        if isinstance(node, ast.Lambda):
            args = node.args
            for default in args.defaults + args.kw_defaults:
                if default is not None:
                    walk(default, local_names)
            scope = set(local_names)
            scope.update(arg.arg for arg in args.posonlyargs + args.args + args.kwonlyargs)
            scope.update(arg.arg for arg in (args.vararg, args.kwarg) if arg)
            walk(node.body, scope)
            return

        if isinstance(node, ast.AugAssign) and isinstance(node.target, ast.Name):
            if node.target.id not in local_names:
                events.append((node.lineno, node.col_offset, "load", node.target.id))
        elif isinstance(node, ast.alias):
            bound = node.asname or node.name.split(".")[0]
            events.append((getattr(node, "lineno", 0), 0, "store", bound))
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            events.append((node.lineno, node.col_offset, "store", node.name))
        elif isinstance(node, ast.ExceptHandler) and node.name:
            events.append((node.lineno, node.col_offset, "store", node.name))

        for child in ast.iter_child_nodes(node):
            walk(child, local_names)

    for statement in func.body:
        walk(statement, set())
    return sorted(events)


class ExtractMethodRefactoring(Refactoring):
    """Move lines ``start..end`` of a function into a new function or method."""

    def __init__(
        self,
        root: Union[str, Path],
        file: str,
        function: str,
        start: int,
        end: int,
        new_name: str,
    ) -> None:
        super().__init__(root)
        self.file = file
        self.function = function
        self.start = start
        self.end = end
        self.new_name = new_name
        self.description = f"Extract Method: {file}:{start}-{end} of {function} -> {new_name}"

    # ---------------------------------------------------------------- locate
    def _locate(self, tree: ast.Module) -> Tuple[Optional[ast.ClassDef], FunctionNode]:
        def funcs(body):
            return [n for n in body if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))]

        parts = self.function.split(".")
        classes = {n.name: n for n in tree.body if isinstance(n, ast.ClassDef)}
        if len(parts) == 2 and parts[0] in classes:
            owner = classes[parts[0]]
            matches = [f for f in funcs(owner.body) if f.name == parts[1]]
            if matches:
                return owner, matches[0]
        elif len(parts) == 1:
            matches = [f for f in funcs(tree.body) if f.name == parts[0]]
            if matches:
                return None, matches[0]
            found = [(c, f) for c in classes.values() for f in funcs(c.body) if f.name == parts[0]]
            if len(found) == 1:
                return found[0]
            if len(found) > 1:
                raise RefactoringError(f"'{self.function}' is ambiguous; use Class.method")
        raise RefactoringError(f"Function '{self.function}' not found in {self.file}")

    def _check_name_free(self, tree: ast.Module, owner: Optional[ast.ClassDef]) -> None:
        if not self.new_name.isidentifier():
            raise RefactoringError(f"'{self.new_name}' is not a valid name")
        scope = owner.body if owner else tree.body
        for node in scope:
            name = getattr(node, "name", None)
            if name == self.new_name:
                raise RefactoringError(f"'{self.new_name}' already exists here")

    def _find_block(self, func: FunctionNode) -> List[ast.stmt]:
        for stmts in _statement_lists(func):
            for i, first in enumerate(stmts):
                if first.lineno != self.start:
                    continue
                for j in range(i, len(stmts)):
                    if stmts[j].end_lineno == self.end:
                        return stmts[i : j + 1]
        raise RefactoringError(
            f"Lines {self.start}-{self.end} are not a complete block of statements "
            f"inside '{self.function}'"
        )

    # --------------------------------------------------------------- analyse
    def _analyse(self, func: FunctionNode, is_method: bool) -> Tuple[List[str], List[str]]:
        events = _events(func)
        args = func.args
        params = {a.arg for a in args.posonlyargs + args.args + args.kwonlyargs}
        params |= {a.arg for a in (args.vararg, args.kwarg) if a}
        in_block = [e for e in events if self.start <= e[0] <= self.end]
        defined_before = params | {e[3] for e in events if e[2] == "store" and e[0] < self.start}
        loaded_after = {e[3] for e in events if e[2] == "load" and e[0] > self.end}
        needed: List[str] = []
        for _, _, kind, name in in_block:
            if kind == "load" and name in defined_before and name not in needed:
                needed.append(name)
        returned: List[str] = []
        for _, _, kind, name in in_block:
            if kind == "store" and name in loaded_after and name not in returned:
                returned.append(name)
        if is_method:
            self_name = (args.posonlyargs + args.args)[0].arg
            needed = [n for n in needed if n != self_name]
        return needed, returned

    # --------------------------------------------------------------- rewrite
    def _plan(self) -> Dict[Path, str]:
        path = self.resolve(self.file)
        raw = read_text(path)
        newline = "\r\n" if "\r\n" in raw else "\n"
        source = raw.replace("\r\n", "\n")
        try:
            tree = ast.parse(source)
        except SyntaxError as exc:
            raise RefactoringError(f"{self.file} has a syntax error: {exc}") from exc
        owner, func = self._locate(tree)
        self._check_name_free(tree, owner)
        if func.decorator_list and owner:
            names = {ast.unparse(d) for d in func.decorator_list}
            if names & {"staticmethod", "classmethod"}:
                raise RefactoringError("Static and class methods are not supported")
        block = self._find_block(func)
        checker = _SafetyChecker()
        for stmt in block:
            checker.visit(stmt)
        needed, returned = self._analyse(func, owner is not None)
        result = self._rewrite(source, owner is not None, func, block, needed, returned)
        return {path: result.replace("\n", newline)}

    def _rewrite(
        self,
        source: str,
        is_method: bool,
        func: FunctionNode,
        block: List[ast.stmt],
        needed: List[str],
        returned: List[str],
    ) -> str:
        lines = source.split("\n")
        base = block[0].col_offset
        body_lines = []
        for line in lines[self.start - 1 : self.end]:
            if not line.strip():
                body_lines.append("")
            elif line.startswith(" " * base):
                body_lines.append(line[base:])
            else:
                raise RefactoringError("Block contains text indented less than the code")
        indent = " " * func.col_offset
        self_name = ""
        header_args = list(needed)
        if is_method:
            self_name = (func.args.posonlyargs + func.args.args)[0].arg
            header_args = [self_name] + header_args
        new_def = [f"{indent}def {self.new_name}({', '.join(header_args)}):"]
        new_def.append(f'{indent}    """Extracted from {func.name}."""')
        new_def += [f"{indent}    {ln}" if ln else "" for ln in body_lines]
        if returned:
            new_def.append(f"{indent}    return {', '.join(returned)}")
        target = f"{self_name}.{self.new_name}" if is_method else self.new_name
        call = f"{target}({', '.join(needed)})"
        if returned:
            call = f"{', '.join(returned)} = {call}"
        call_line = " " * base + call
        func_end = func.end_lineno or self.end
        return "\n".join(
            lines[: self.start - 1]
            + [call_line]
            + lines[self.end : func_end]
            + [""]
            + new_def
            + lines[func_end:]
        )
