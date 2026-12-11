"""PlantUML back-end."""

from __future__ import annotations

from typing import List

from codelens.parser.models import ProjectModel
from codelens.uml.base import ClassCollector, DiagramWriter, safe_id


class PlantUMLWriter(DiagramWriter):
    """Writes ``.puml`` text."""

    name = "plantuml"
    extension = ".puml"

    def class_diagram(self, project: ProjectModel) -> str:
        collector = ClassCollector()
        project.accept(collector)
        inheritance, associations, external = collector.relations()
        out: List[str] = ["@startuml", "skinparam classAttributeIconSize 0", ""]
        for name in sorted(external):
            out.append(f'class "{name}" as ext_{safe_id(name)} <<external>>')
        for info in collector.classes:
            out.append(f'class "{info.model.name}" as {info.ident} {{')
            out.extend(f"  {line}" for line in info.members)
            if info.members and info.operations:
                out.append("  --")
            out.extend(f"  {line}" for line in info.operations)
            out.append("}")
        out.append("")
        out.extend(f"{base} <|-- {child}" for base, child in inheritance)
        out.extend(f"{src} --> {dst}" for src, dst in associations)
        out.append("@enduml")
        return "\n".join(out) + "\n"

    def package_diagram(self, project: ProjectModel) -> str:
        deps = project.module_dependencies()
        packages: dict = {}
        for module in project.modules:
            pkg = module.name.rsplit(".", 1)[0] if "." in module.name else "(root)"
            packages.setdefault(pkg, []).append(module.name)
        out = ["@startuml", "left to right direction", ""]
        for pkg, names in sorted(packages.items()):
            out.append(f'package "{pkg}" {{')
            for name in sorted(names):
                label = name.rsplit(".", 1)[-1]
                out.append(f'  component "{label}" as {safe_id(name)}')
            out.append("}")
        out.append("")
        for source, targets in sorted(deps.items()):
            for target in sorted(targets):
                out.append(f"{safe_id(source)} --> {safe_id(target)}")
        out.append("@enduml")
        return "\n".join(out) + "\n"
