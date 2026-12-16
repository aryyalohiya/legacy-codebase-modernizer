"""Python's import rules.

Turn each import into the project file it refers to, or mark it as an outside library. All paths
are relative to the workspace, with forward slashes; project_files is every project .py path.
"""

from dataclasses import dataclass

from project.languages.models import ImportInfo


@dataclass
class ResolvedImports:
    """What one file imports; both lists are sorted, without duplicates."""

    project: list[str]  # project files
    external: list[str]  # modules outside the project, e.g. "datetime"


def module_to_file(module: str, project_files: set[str], base: str = "") -> str | None:
    """Return the file of a dotted module name, looked up from folder base ("" = the root)."""
    path = module.replace(".", "/")
    if base:
        path = f"{base}/{path}"
    for candidate in (f"{path}.py", f"{path}/__init__.py"):
        if candidate in project_files:
            return candidate
    return None


def resolve_import(importer: str, imp: ImportInfo, project_files: set[str]) -> list[str]:
    """Return the project files one import statement refers to, without the importer itself."""
    for base in _places_to_look(importer, imp.level):
        files = _files_from(base, imp, project_files) - {importer}
        if files:  # the first place that gives any file wins
            return sorted(files)
    return []


def resolve_file_imports(
    importer: str, imports: list[ImportInfo], project_files: set[str]
) -> ResolvedImports:
    """Sort every import of one file into project files and outside modules."""
    project: set[str] = set()
    external: set[str] = set()
    for imp in imports:
        if imp.module == "__future__":  # a language switch, not a real module
            continue
        files = resolve_import(importer, imp, project_files)
        project.update(files)
        # A relative import without files points at a missing file, so it is dropped. A file can
        # also import itself ("from app import x" in app/__init__.py): that is not external.
        imports_itself = module_to_file(imp.module, project_files) == importer
        if not files and imp.level == 0 and not imports_itself:
            external.add(imp.module)
    return ResolvedImports(project=sorted(project), external=sorted(external))


def _places_to_look(importer: str, level: int) -> list[str]:
    """Return the folders to look up an import from, in order ("" = the workspace root)."""
    folders = importer.split("/")[:-1]
    if level == 0:
        # Python 2 allowed "import utils" to mean a file next to the importer
        return ["/".join(folders), ""]
    folders_up = level - 1  # one dot is the importer's own folder
    if folders_up > len(folders):  # above the workspace
        return []
    return ["/".join(folders[: len(folders) - folders_up])]


def _files_from(base: str, imp: ImportInfo, project_files: set[str]) -> set[str]:
    """Return the files an import refers to when looked up from one folder."""
    modules = [imp.module] if imp.module else []
    for name in imp.names:  # in "from X import a", a can be a file of its own: X/a.py
        if name != "*":
            modules.append(f"{imp.module}.{name}" if imp.module else name)
    found = {module_to_file(module, project_files, base) for module in modules}
    return {file for file in found if file is not None}
