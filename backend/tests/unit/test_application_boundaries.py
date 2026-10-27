"""The folder layout of the backend, enforced: a shared core (`domain`, `repositories`,
`services`, `server_events`, `http_shared`) and two applications on top of it (`rest_api` and
`events_service`) that depend on the core but never on each other, and web frameworks that stay
inside the application that is built on them.

Without these checks the layout would drift back into code that "works" but that one application
borrows from the other, which is what the layout exists to prevent."""

import ast
from pathlib import Path

import pytest

from tests.database_helpers import BACKEND_DIRECTORY

APP_DIRECTORY = BACKEND_DIRECTORY / "app"
SHARED_CORE_PACKAGES = {"domain", "repositories", "services", "server_events", "http_shared"}
APPLICATION_PACKAGES = {"rest_api", "events_service"}


def list_modules_of_package(package: str) -> list[Path]:
    return sorted((APP_DIRECTORY / package).rglob("*.py"))


def list_imported_module_names(module_path: Path) -> set[str]:
    tree = ast.parse(module_path.read_text(encoding="utf-8"))
    imported: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imported.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module is not None:
            imported.add(node.module)
    return imported


def find_modules_importing(packages: set[str], imported_prefixes: set[str]) -> list[str]:
    """The modules of `packages` that import anything starting with one of the prefixes."""
    offenders = []
    for package in sorted(packages):
        for module_path in list_modules_of_package(package):
            for imported_name in list_imported_module_names(module_path):
                if any(
                    imported_name == prefix or imported_name.startswith(f"{prefix}.")
                    for prefix in imported_prefixes
                ):
                    offenders.append(
                        f"{module_path.relative_to(APP_DIRECTORY)} imports {imported_name}"
                    )
    return offenders


def test_the_layout_has_exactly_the_expected_packages() -> None:
    packages = {
        path.name
        for path in APP_DIRECTORY.iterdir()
        if path.is_dir() and path.name != "__pycache__"
    }

    assert packages == SHARED_CORE_PACKAGES | APPLICATION_PACKAGES


def test_the_shared_core_never_imports_an_application() -> None:
    offenders = find_modules_importing(SHARED_CORE_PACKAGES, {"app.rest_api", "app.events_service"})

    assert offenders == []


def test_the_rest_api_never_imports_the_events_service() -> None:
    assert find_modules_importing({"rest_api"}, {"app.events_service"}) == []


def test_the_events_service_never_imports_the_rest_api() -> None:
    assert find_modules_importing({"events_service"}, {"app.rest_api"}) == []


@pytest.mark.parametrize(
    ("forbidden_framework", "packages_that_may_use_it"),
    [
        ("flask", {"rest_api"}),
        ("werkzeug", {"rest_api"}),
        ("starlette", {"events_service"}),
        ("uvicorn", set()),
    ],
)
def test_a_web_framework_stays_inside_the_application_built_on_it(
    forbidden_framework: str, packages_that_may_use_it: set[str]
) -> None:
    packages_that_must_not_use_it = (
        SHARED_CORE_PACKAGES | APPLICATION_PACKAGES
    ) - packages_that_may_use_it

    assert find_modules_importing(packages_that_must_not_use_it, {forbidden_framework}) == []


def test_only_the_repositories_use_sqlalchemy() -> None:
    other_packages = (SHARED_CORE_PACKAGES | APPLICATION_PACKAGES) - {"repositories"}

    assert find_modules_importing(other_packages, {"sqlalchemy"}) == []
