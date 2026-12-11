"""Mermaid back-end (renders directly in GitHub and in the HTML report)."""

from __future__ import annotations

from typing import List

from codelens.parser.models import ProjectModel
from codelens.uml.base import ClassCollector, DiagramWriter, safe_id


class MermaidWriter(DiagramWriter):
    """Writes ``.mmd`` text."""

    name = "mermaid"
    extension = ".mmd"

    def class_diagram(self, project: ProjectModel) -> str:
        collector = ClassCollector()
        project.accept(collector)
        inheritance, associations, external = collector.relations()
        out: List[str] = ["classDiagram"]
        for name in sorted(external):
            out.append(f"  class ext_{safe_id(name)} {{")
            out.append("    <<external>>")
            out.append("  }")
        for info in collector.classes:
            out.append(f"  class {info.ident} {{")
            out.extend(f"    {line}" for line in info.members + info.operations)
            out.append("  }")
            if info.ident != info.model.name:
                out.append(f'  %% {info.ident} is "{info.model.name}"')
        out.extend(f"  {base} <|-- {child}" for base, child in inheritance)
        out.extend(f"  {src} --> {dst}" for src, dst in associations)
        return "\n".join(out) + "\n"

    def package_diagram(self, project: ProjectModel) -> str:
        deps = project.module_dependencies()
        packages: dict = {}
        for module in project.modules:
            pkg = module.name.rsplit(".", 1)[0] if "." in module.name else "root"
            packages.setdefault(pkg, []).append(module.name)
        out = ["flowchart LR"]
        for pkg, names in sorted(packages.items()):
            out.append(f'  subgraph {safe_id("pkg_" + pkg)}["{pkg}"]')
            for name in sorted(names):
                out.append(f'    {safe_id(name)}["{name.rsplit(".", 1)[-1]}"]')
            out.append("  end")
        for source, targets in sorted(deps.items()):
            for target in sorted(targets):
                out.append(f"  {safe_id(source)} --> {safe_id(target)}")
        return "\n".join(out) + "\n"
