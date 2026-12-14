"""Low-level cell tools of the gdrive MCP server, and which tools the agent may see."""
from types import SimpleNamespace

import pytest

from app import mcp_hub
from mcp_servers import gdrive


@pytest.fixture
def sample(monkeypatch):
    monkeypatch.setattr(gdrive, "B", gdrive.SampleBackend())
    return gdrive.B


def test_cells_get_returns_values_formulas_raw(sample):
    gdrive.sheet_cells_set("sample-rates", [{"range": "Rates!D2", "values": [["=B2*2"]]}])
    out = gdrive.sheet_cells_get("sample-rates", ["Rates!B2:D2"])
    got = out["ranges"][0]
    assert got["formulas"][0][2] == "=B2*2"
    assert got["values"][0][0] == "412.5"
    assert got["raw"][0][0] == 412.5


def test_cells_set_batch_writes_all_ranges(sample):
    out = gdrive.sheet_cells_set("sample-rates", [{"range": "Rates!B3", "values": [["400"]]},
                                                  {"range": "Rates!C4", "values": [["31/12/2027"]]}])
    assert out["updated_cells"] == 2
    got = gdrive.sheet_cells_get("sample-rates", ["Rates!B3", "Rates!C4"])["ranges"]
    assert got[0]["values"] == [["400"]]
    assert got[1]["formulas"][0][0] != ""


def test_cells_get_unknown_tab_errors(sample):
    with pytest.raises(Exception):
        gdrive.sheet_cells_get("sample-rates", ["Nope!A1"])


def test_low_level_write_tools_hidden_from_agent(monkeypatch):
    ro = SimpleNamespace(read_only_hint=True)
    rw = SimpleNamespace(read_only_hint=False)
    names = ["sheet_read", "sheet_cells_get", "sheet_cells_set", "sheet_update_cells", "sheet_append_row"]
    tools = [SimpleNamespace(name=n, description=n, input_schema={"type": "object", "properties": {}},
                             annotations=ro if n in ("sheet_read", "sheet_cells_get") else rw) for n in names]
    fake = mcp_hub.Server(id="gdrive", name="Google Drive", description="", kind="stdio")
    fake.client, fake.tools = object(), tools
    monkeypatch.setattr(mcp_hub, "SERVERS", {"gdrive": fake})
    offered = [t.spec.name for t in mcp_hub.agent_tools()]
    assert "gdrive__sheet_read" in offered
    assert not set(offered) & mcp_hub.AGENT_HIDDEN
    assert {"gdrive__sheet_cells_set", "gdrive__sheet_update_cells", "gdrive__sheet_append_row"} <= mcp_hub.AGENT_HIDDEN
