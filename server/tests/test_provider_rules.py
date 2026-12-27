"""One vendor never affects another: enforced, not hoped for.

- A vendor's folder imports ``providers.base``, ``.common``, ``.reasons``, ``.vendors`` and the interface
  files of toolkit and gateway; never another vendor's folder.
- Shared code does not contain a vendor's id.
- The registry works with any vendor missing or broken.
- Every vendor passes the same contract suite.
"""

import ast
import fnmatch
import importlib
import re
import shutil
import sys
from pathlib import Path

import pytest

from thingprism.integrations.providers.base import (
    DesktopProgram,
    Homes,
    LoginMethod,
    Machine,
    OpenMode,
    Provider,
    ProviderKind,
    Use,
)
from thingprism.integrations.providers.registry import registry
from thingprism.integrations.providers.vendors import VENDORS

PACKAGE = Path(__file__).resolve().parents[1] / "src" / "thingprism"
FOLDER = PACKAGE / "integrations" / "providers"
IDS = registry.vendor_ids()
ALLOWED = ("base", "common", "reasons", "vendors")
INTERFACES = ("thingprism.core", "thingprism.integrations.llm", "thingprism.integrations.toolkit")
SHARED = ("core", "modules", "runner", "integrations/toolkit", "integrations/llm", "integrations/proxies",
          "integrations/providers/common", "integrations/providers/base.py",
          "integrations/providers/registry.py")  # fmt: skip


def imports(path: Path) -> list[tuple[int, str]]:
    """``(levels up, module)`` of every import."""
    found: list[tuple[int, str]] = []
    for node in ast.walk(ast.parse(path.read_text(), filename=str(path))):
        if isinstance(node, ast.Import):
            found += [(0, alias.name) for alias in node.names]
        elif isinstance(node, ast.ImportFrom):
            names = [node.module] if node.module else [alias.name for alias in node.names]
            found += [(node.level, name) for name in names]
    return found


@pytest.mark.parametrize("vendor", IDS)
def test_a_vendor_imports_no_other_vendor(vendor: str) -> None:
    for path in sorted((FOLDER / vendor).rglob("*.py")):
        depth = len(path.relative_to(FOLDER / vendor).parts)
        for level, name in imports(path):
            if level == 0 and name.startswith("thingprism"):
                # The bare package: only its version number.
                assert name == "thingprism" or name.startswith(INTERFACES), f"{path.name} imports {name}"
            elif level == depth + 1:
                assert name.split(".")[0] in ALLOWED, f"{path.name} imports {name}"
            else:
                assert level <= depth, f"{path.name} imports {'.' * level}{name}"


def test_shared_code_names_no_vendor() -> None:
    """Quoted ids only: words in comments and texts for the user do no harm."""
    names = "|".join(sorted(re.escape(i) for i in IDS if i != "custom"))
    quoted = re.compile(rf"""["'](?:{names})["']""")
    found: list[str] = []
    for place in SHARED:
        root = PACKAGE / place
        for path in [root] if root.is_file() else sorted(root.rglob("*.py")):
            for number, line in enumerate(path.read_text().splitlines(), 1):
                code = line.split("#")[0]
                # Signing in to ThingPrism itself with Google or GitHub is another matter.
                if quoted.search(code) and "import" not in code and "github" not in code:
                    found.append(f"{path.relative_to(PACKAGE)}:{number}: {line.strip()}")
    assert found == []


# ------------------------------------------------------------------ the registry


@pytest.fixture
def forget_copies():
    before = set(sys.modules), list(sys.path)
    yield
    for name in set(sys.modules) - before[0]:
        del sys.modules[name]
    sys.path[:] = before[1]


@pytest.mark.usefixtures("forget_copies")
@pytest.mark.parametrize("vendor", IDS)
def test_the_others_work_without_a_vendor(vendor: str, tmp_path: Path) -> None:
    name = f"without_{vendor}"
    shutil.copytree(FOLDER, tmp_path / name, ignore=shutil.ignore_patterns("__pycache__", "* 2.py"))
    shutil.rmtree(tmp_path / name / vendor)
    sys.path.insert(0, str(tmp_path))
    found = importlib.import_module(f"{name}.registry").Registry(tmp_path / name, name)
    assert sorted(p.id for p in found.all()) == [i for i in IDS if i != vendor]
    assert found.problems() == {}


@pytest.mark.usefixtures("forget_copies")
@pytest.mark.parametrize("vendor", IDS)
def test_a_broken_vendor_is_reported_and_left_out(vendor: str, tmp_path: Path) -> None:
    name = f"broken_{vendor}"
    shutil.copytree(FOLDER, tmp_path / name, ignore=shutil.ignore_patterns("__pycache__", "* 2.py"))
    (tmp_path / name / vendor / "__init__.py").write_text("raise RuntimeError('a mistake')\n")
    sys.path.insert(0, str(tmp_path))
    found = importlib.import_module(f"{name}.registry").Registry(tmp_path / name, name)
    assert sorted(p.id for p in found.all()) == [i for i in IDS if i != vendor]
    assert found.problems() == {vendor: "RuntimeError: a mistake"}


@pytest.mark.usefixtures("forget_copies")
def test_a_new_vendor_is_one_new_folder(tmp_path: Path) -> None:
    name = "with_a_new_one"
    shutil.copytree(FOLDER, tmp_path / name, ignore=shutil.ignore_patterns("__pycache__", "* 2.py"))
    (tmp_path / name / "brandnew").mkdir()
    (tmp_path / name / "brandnew" / "__init__.py").write_text(
        "from ..common.api_vendor import api_vendor\n"
        "PROVIDER = api_vendor(id='brandnew', name='New', vendor_id='custom', order=1)\n"
    )
    sys.path.insert(0, str(tmp_path))
    found = importlib.import_module(f"{name}.registry").Registry(tmp_path / name, name)
    assert found.all()[0].id == "brandnew"
    assert found.get("brandnew").describe().login_methods == ["api_key"]


def test_every_vendor_of_this_build_loads() -> None:
    assert registry.problems() == {}
    assert [p.id for p in registry.all()] and len(registry.all()) == len(IDS)


# ------------------------------------------------------------------ the contract suite

MACHINE = Machine(system="linux", home=Path("/home/me"), environ={})


@pytest.fixture(params=IDS)
def provider(request: pytest.FixtureRequest) -> Provider:
    found = registry.get(request.param)
    assert found is not None
    return found


def test_it_describes_itself(provider: Provider) -> None:
    shown = provider.describe()
    assert shown.id == provider.id and shown.name and shown.icon
    assert provider.descriptor.vendor_id in VENDORS
    assert shown.login_methods, "nobody could add an account"
    assert len(set(shown.login_methods)) == len(shown.login_methods)
    assert shown.model_validate_json(shown.model_dump_json()) == shown


def test_what_it_offers_exists(provider: Provider) -> None:
    kind, use = provider.descriptor.kind, provider.descriptor.use
    if kind is ProviderKind.API:
        assert use is Use.GATEWAY and provider.launch is None and provider.isolation is None
        assert provider.descriptor.login_methods == (LoginMethod.API_KEY,)
        return
    if kind is ProviderKind.TOOL:
        assert use is Use.WORK
        assert provider.isolation is not None and provider.launch is not None
        assert provider.cli is not None or provider.desktop is not None
        assert provider.hosts
    needs_command = {LoginMethod.BROWSER, LoginMethod.LINK, LoginMethod.DEVICE_CODE, LoginMethod.API_KEY}
    if needs_command & set(provider.descriptor.login_methods) and kind is ProviderKind.TOOL:
        assert provider.sign_in is not None and provider.cli is not None


def test_private_things_are_never_shared_or_copied(provider: Provider) -> None:
    isolation = provider.isolation
    if isolation is None:
        return
    assert isolation.private
    for item in isolation.shared:
        assert not any(fnmatch.fnmatch(item.name, p) for p in isolation.private), item.name
        assert not Path(item.name).is_absolute() and ".." not in Path(item.name).parts
        assert ".sqlite" not in item.name and not item.name.endswith(".db"), "databases must not be linked"
    if isinstance(provider.desktop, DesktopProgram):
        for name in provider.desktop.copyable:
            assert not any(
                fnmatch.fnmatch(part, p) for part in Path(name).parts for p in isolation.private
            ), name


def test_an_account_gets_its_own_directory_and_the_original_is_left_alone(
    provider: Provider, tmp_path: Path
) -> None:
    isolation = provider.isolation
    if isolation is None:
        return
    machine = Machine(system="linux", home=tmp_path / "home", environ={})
    original = isolation.original(machine)
    assert original.is_relative_to(machine.home)
    account = Homes(account=tmp_path / "account", original=original)
    env = isolation.environment(account, machine)
    if provider.descriptor.login_methods == (LoginMethod.EXISTING,):
        # One sign-in per computer, used where it is: there is nothing an account could have of its own.
        assert env == {} and isolation.shared == () and provider.movable is None
        return
    assert str(tmp_path / "account") in env.values()
    assert "HOME" not in env, "changing HOME would hide the keychain from the tool"
    assert isolation.environment(Homes(account=None, original=original), machine) == {}
    # What it sets it also removes when inherited, or a nested start would keep another account's.
    for name in env:
        assert any(fnmatch.fnmatchcase(name, p) for p in isolation.scrub), name


def test_its_actions_and_options_can_be_shown(provider: Provider) -> None:
    names = [a.name for a in provider.actions]
    assert len(set(names)) == len(names)
    assert all(re.fullmatch(r"[a-z_]+", n) for n in (*names, *provider.panels))
    if provider.options_model is not None:
        assert provider.options_model().model_dump() is not None, "every option needs a default"
    assert OpenMode.CLI not in provider.open_modes or provider.cli is not None
