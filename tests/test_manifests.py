import re
from pathlib import Path
from xml.etree import ElementTree

import yaml
from dify_plugin.core.entities.plugin.setup import PluginConfiguration
from dify_plugin.entities.tool import ToolProviderConfiguration

ROOT = Path(__file__).resolve().parents[1]
EXPECTED_TOOLS = {
    "webhound_start_report",
    "webhound_start_dataset",
    "webhound_watch",
    "webhound_get_output",
    "webhound_get_evidence_pack",
    "webhound_help",
    "webhound_account",
}
RETIRED_PARAMETER_NAMES = {
    "model",
    "mode",
    "default_model",
    "max_mode",
    "resolved_model",
}


def load_yaml(path: Path) -> dict:
    with path.open(encoding="utf-8") as handle:
        return yaml.safe_load(handle)


def test_manifest_and_provider_validate_against_current_sdk(
    monkeypatch,
) -> None:
    manifest = load_yaml(ROOT / "manifest.yaml")
    PluginConfiguration(**manifest)

    monkeypatch.chdir(ROOT)
    provider = load_yaml(ROOT / "provider/webhound.yaml")
    ToolProviderConfiguration(**provider)


def test_marketplace_project_structure_and_identity() -> None:
    required = [
        ROOT / "manifest.yaml",
        ROOT / "README.md",
        ROOT / "PRIVACY.md",
        ROOT / "_assets/icon.svg",
        ROOT / "_assets/icon-dark.svg",
    ]
    assert all(path.is_file() and path.stat().st_size > 0 for path in required)

    manifest = load_yaml(ROOT / "manifest.yaml")
    provider = load_yaml(ROOT / "provider/webhound.yaml")
    assert manifest["author"] == "webhoundai"
    assert manifest["version"] == "0.1.1"
    assert manifest["meta"]["version"] == "0.0.2"
    assert manifest["privacy"] == "PRIVACY.md"
    assert provider["identity"]["author"] == manifest["author"]
    assert provider["credentials_for_provider"] == {
        "webhound_key": provider["credentials_for_provider"]["webhound_key"],
    }
    assert provider["credentials_for_provider"]["webhound_key"]["type"] == "secret-input"
    assert provider["credentials_for_provider"]["webhound_key"]["required"] is True


def test_exact_tool_set_and_no_retired_control_fields() -> None:
    provider = load_yaml(ROOT / "provider/webhound.yaml")
    tool_paths = [ROOT / path for path in provider["tools"]]
    tools = [load_yaml(path) for path in tool_paths]

    assert {tool["identity"]["name"] for tool in tools} == EXPECTED_TOOLS
    for tool in tools:
        parameter_names = {parameter["name"] for parameter in tool.get("parameters", [])}
        assert parameter_names.isdisjoint(RETIRED_PARAMETER_NAMES)
        assert tool["output_schema"]["type"] == "object"
        assert {"summary", "result"}.issubset(
            tool["output_schema"]["properties"],
        )
        source = ROOT / tool["extra"]["python"]["source"]
        assert source.is_file()


def test_start_tools_require_visible_budget_and_confirmation() -> None:
    for name in ("webhound_start_report", "webhound_start_dataset"):
        tool = load_yaml(ROOT / f"tools/{name}.yaml")
        parameters = {parameter["name"]: parameter for parameter in tool["parameters"]}
        assert parameters["budget"]["required"] is True
        assert "default" not in parameters["budget"]
        assert parameters["budget"]["min"] == 1
        assert parameters["budget"]["max"] == 500
        assert parameters["confirm_spend"]["required"] is True
        description = tool["description"]["llm"]
        assert "research harness built with DeepSeek V4 Pro and GPT-5.4" in description
        assert "done=true" in description


def test_readme_and_privacy_state_per_workspace_key_boundary() -> None:
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    privacy = (ROOT / "PRIVACY.md").read_text(encoding="utf-8")
    assert "Every Dify workspace must provide its own key." in readme
    assert "does not contain a publisher-owned Webhound credential" in privacy
    assert "done=true" in readme
    assert "output_ready=true" in readme
    assert "https://www.webhound.ai/privacy" in privacy
    assert re.search(r"[\u3400-\u9fff]", readme) is None


def test_no_webhound_secret_is_committed() -> None:
    credential_pattern = re.compile(r"\bwh_(?!test_)[A-Za-z0-9_-]{12,}\b")
    for path in ROOT.rglob("*"):
        if (
            path.is_file()
            and ".git" not in path.parts
            and ".venv" not in path.parts
            and "__pycache__" not in path.parts
            and ".pytest_cache" not in path.parts
            and ".ruff_cache" not in path.parts
            and path.suffix not in {".difypkg", ".pyc"}
        ):
            content = path.read_text(encoding="utf-8")
            assert credential_pattern.search(content) is None, path


def test_icons_are_valid_svg_and_not_template_assets() -> None:
    for name in ("icon.svg", "icon-dark.svg"):
        icon = ROOT / "_assets" / name
        root = ElementTree.parse(icon).getroot()  # noqa: S314 - trusted local asset
        assert root.tag.endswith("svg")
        assert "Webhound" in icon.read_text(encoding="utf-8")


def test_dependency_floor_meets_marketplace_requirement() -> None:
    requirements = (ROOT / "requirements.txt").read_text(encoding="utf-8")
    assert "dify_plugin>=0.9.0,<0.10.0" in requirements
