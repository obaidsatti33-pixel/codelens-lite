# CodeLens Lite

A command-line tool that takes a **GitHub repository URL** (or a local folder) and:

1. clones / updates it with git,
2. parses the Python code with the standard `ast` module,
3. recovers **UML class and package diagrams** (PlantUML and Mermaid),
4. computes **metrics** (LOC, cyclomatic complexity, coupling),
5. detects **code smells** (Long Method, God Class, High Coupling, Duplicate Code),
6. ranks **refactoring suggestions** by impact,
7. applies **Rename** and **Extract Method** automatically, with **undo** and a
   before/after metrics table,
8. writes a text, HTML and JSON **report**.

Pure standard library: no pip dependencies. Only `git` must be installed.

## Install

```bash
git clone https://github.com/obaidsatti33-pixel/codelens-lite.git
cd codelens-lite
python -m pip install -e .
# or without installing:  python -m codelens ...
```

## Usage

```bash
# Full analysis of a GitHub repo (clones into ./codelens_workspace)
codelens analyze https://github.com/pallets/click -o out

# Or a local folder, with stricter thresholds
codelens analyze ./my_project --max-method-lines 20 --max-imports 6

# Thresholds from a file (see codelens.example.json); CLI flags override it
codelens analyze ./my_project --config codelens.json

# Git helpers
codelens clone  https://github.com/owner/repo
codelens pull   https://github.com/owner/repo
codelens branches https://github.com/owner/repo

# Refactoring (works on a local folder; every step can be undone)
codelens refactor extract ./repo shop/orders.py process_order 8 31 price_lines
codelens refactor rename  ./repo get_qty quantity_of
codelens refactor history ./repo
codelens refactor undo    ./repo
```

Output folder (default `codelens_output/<repo>/`):

| File | Content |
|---|---|
| `report.html` | metrics, smells, ranked suggestions, diagrams (Mermaid renders in the browser) |
| `report.txt` | the same as plain text |
| `metrics.json` | machine-readable metrics, smells and thresholds |
| `class_diagram.puml` / `.mmd` | class diagram (PlantUML / Mermaid) |
| `package_diagram.puml` / `.mmd` | module dependency diagram |

Render `.puml` with the PlantUML VS Code extension or plantuml.com; `.mmd` renders on
GitHub, in VS Code (Mermaid extension) or mermaid.live.

## Smell rules (all thresholds configurable)

| Smell | Default rule |
|---|---|
| Long Method | more than 30 lines **or** cyclomatic complexity above 10 |
| God Class | more than 15 methods **or** more than 400 lines |
| High Coupling | module imports more than 8 distinct modules |
| Duplicate Code | identical block of 5+ lines (ignoring blanks, comments, spacing) |

## Architecture

```
cli ──> report ──> analyzer ──> parser
 │         └──────> uml ──────> parser
 ├──────> refactor ──> analyzer ──> parser
 └──────> git_ops
config (leaf, used by analyzer and cli)
```

No circular dependencies: arrows only point downwards.

| Package | Responsibility |
|---|---|
| `git_ops` | clone, pull, branches, friendly errors (bad URL, private repo, network) |
| `parser` | source to `ProjectModel` (modules, classes, methods, imports) |
| `analyzer` | metrics, smell rules, ranked suggestions |
| `uml` | class and package diagrams |
| `refactor` | Rename and Extract Method as undoable commands |
| `report` | text, HTML, JSON |
| `cli` | argument parsing and orchestration |

### Design patterns used

| Pattern | Where | Why |
|---|---|---|
| **Factory Method** | `parser.ParserFactory` | add a new language without touching callers |
| **Visitor** | `ModelVisitor` with `MetricsVisitor`, `ClassCollector` | new analyses without changing model classes |
| **Strategy** | `SmellRule` subclasses plugged into `SmellDetector` | add or swap smell rules freely |
| **Command** | `Refactoring` (`execute` / `undo`) and `Refactorer` | undo history, uniform before/after metrics |

## Tests and quality

```bash
pip install -r requirements-dev.txt
pytest --cov=codelens          # or: python -m unittest discover -s tests -t .
black --check codelens tests
pylint codelens --fail-under=8
```

CI (`.github/workflows/ci.yml`) runs black, pylint and pytest with a 70% coverage gate.

## Known limitations

* Python only (the parser layer is built for more languages; see `ParserFactory.register`).
* Extract Method handles blocks without `return`/`yield`/`await`; static and class
  methods are refused rather than guessed.
* Rename is name-based (no type resolution): every identifier with that name changes,
  and a clash with an existing name is refused.
* Duplicate detection finds identical normalized text, not renamed-variable clones.

## Team workflow (GitHub)

Protect `main` (Settings, Branches): require a pull request, one approving review and
passing CI. Work on `feature/<name>` branches, link every PR to an issue, and tag the
final release `v1.0`.


## Verified quality results

| Quality indicator | Result |
|---|---|
| Unit tests | 95 passed |
| Subtests | 22 passed |
| Statement coverage | 96.22% |
| Pylint | 10.00/10 |
| CI Python versions | 3.10, 3.11, 3.12 |
| Black formatting | Passed |

## Real-world refactoring case study

Repository: https://github.com/thomasahle/sunfish

Baseline commit: `24faa2dfa405e94fbdeab196e1e967e9a1be1404`

Five manual and two automated refactoring operations were performed.

| Metric | Before | After |
|---|---:|---:|
| Lines of code | 1563 | 1576 |
| Average complexity | 7.38 | 7.11 |
| Maximum complexity | 37 | 37 |
| Code smells | 29 | 28 |

Final regression testing: 8 of 10 tests passed.
Two pre-existing errors require the PyPy executable.

The case study also revealed an Extract Method scope-handling
defect, corrected through five dedicated regression tests
and verified in pull request #2.

## Academic project

Course: Software Construction and Design (SCD)

Instructor: Ms. Saiqa Anjum

Submission: December 2026

## Application screenshots

### Analysis dashboard
![Analysis dashboard](docs/screenshots/report-01.jpeg)

### Refactoring recommendations
![Refactoring recommendations](docs/screenshots/report-02.jpeg)

### UML package diagram
![UML package diagram](docs/screenshots/report-06.jpeg)

### Automated testing
![Test results](docs/screenshots/test.jpeg)

### GitHub continuous integration
![GitHub CI](docs/screenshots/ci.jpeg)

