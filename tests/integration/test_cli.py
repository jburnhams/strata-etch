import json
from collections.abc import Callable
from pathlib import Path

from sample import Sample
from strata_python.testing import CliResult

from etch import settings

Cli = Callable[..., CliResult]  # the `cli` fixture (tests/integration/conftest.py)


def test_doctor_reports_the_environment(cli: Cli):
    r = cli("doctor", check=False)
    assert "etch 0.1.0" in r.stdout
    assert "resvg_py" in r.stdout
    assert r.code == 0


def test_an_import_is_kept_in_the_fallback_database_in_the_app_home_and_searched(cli: Cli, sample: Sample):
    out = cli(
        "import",
        "flashtap",
        str(sample.catalogue),
        "--noto",
        str(sample.noto),
        "--lucide",
        str(sample.lucide),
        "--json",
    ).stdout
    assert json.loads(out)["pictures"] == 5
    # no database configured: SQLite in the app's home, migrated on first use
    assert (Path(settings.SETTINGS.home()) / "etch.db").is_file()
    found = json.loads(cli("search", "pet", "--json").stdout)
    assert [p["name"] for p in found["items"]] == ["cat", "dog"]


def test_approval_survives_between_commands_and_requests_are_answered_from_it(cli: Cli, imported: Sample):
    cli("unapprove", "1")
    assert json.loads(cli("request", "cat", "--json").stdout)["state"] == "unapproved"
    cli("approve", "1")
    assert json.loads(cli("request", "cat", "--json").stdout)["state"] == "answered"
    assert len(json.loads(cli("requests", "--json").stdout)["items"]) == 2


def test_settings_are_viewed_and_updated_from_the_command_line(cli: Cli):
    assert "default_look = lucide" in cli("set", "default_look", "lucide").stdout
    assert cli("set", "default_look", " ", check=False).code != 0
    assert cli("set", "nope", "x", check=False).code != 0


def test_the_committed_schema_check_passes(cli: Cli):
    # What CI runs on the Python side, so a stale web/openapi.json fails without Node.
    assert cli("openapi", "--check").code == 0


def test_the_command_line_runs_as_a_real_process(cli_subprocess: Cli, sample: Sample):
    assert "etch 0.1.0" in cli_subprocess("doctor").stdout
    cli_subprocess(
        "import", "flashtap", str(sample.catalogue), "--noto", str(sample.noto), "--lucide", str(sample.lucide)
    )
    assert "elephant" in cli_subprocess("search", "ele").stdout


def test_maps_import_manifest_and_export_round_trip(cli_subprocess: Cli, tmp_path: Path):
    cli_subprocess("look", "add", "own", "--title", "Own")
    imported = json.loads(cli_subprocess("import", "maps", "--look", "own", "--json").stdout)
    assert (imported["concepts"], imported["pictures"], imported["aliases"]) == (4, 4, 2)
    man = json.loads(cli_subprocess("manifest", "--look", "own", "--json").stdout)
    assert {item["name"] for item in man["items"]} == {"map:oceans", "map:uk", "map:uk-seas", "map:world"}
    assert all(len(item["regions_hash"]) == 16 for item in man["items"])
    out_file = tmp_path / "maps-out.json"
    cli_subprocess("export", "maps", "--look", "own", "-o", str(out_file), "--svg-dir", str(tmp_path / "svgs"))
    exported = json.loads(out_file.read_text(encoding="utf-8"))
    assert [m["name"] for m in exported["maps"]] == ["map:oceans", "map:uk", "map:uk-seas", "map:world"]
