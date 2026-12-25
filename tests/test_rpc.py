import io
import json
from pathlib import Path

import pytest

from aether.bridge.rpc import RpcServer


@pytest.mark.asyncio
async def test_rpc_server_round_trip(tmp_path: Path):
    commands = [
        {"id": "1", "cmd": "get_system_info"},
        {"id": "2", "cmd": "get_settings"},
        {"id": "3", "cmd": "save_settings", "params": {"visual_theme": "molten", "threads": 12}},
        {"id": "4", "cmd": "get_history"},
        {"id": "5", "cmd": "does_not_exist"},
        {"id": "6", "cmd": "shutdown"},
    ]
    in_buf = io.StringIO("\n".join(json.dumps(c) for c in commands) + "\nnot-valid-json\n")
    out_buf = io.StringIO()

    server = RpcServer(in_stream=in_buf, out_stream=out_buf, base_dir=tmp_path)
    code = await server.run()
    assert code == 0

    lines = [json.loads(line) for line in out_buf.getvalue().splitlines() if line.strip()]
    ready = next(m for m in lines if m.get("type") == "event" and m.get("event") == "ready")
    assert "version" in ready["data"]
    assert "system_info" in ready["data"]

    responses = {m["id"]: m for m in lines if m.get("type") == "response"}
    assert responses["1"]["ok"] is True
    assert "ffmpeg_ok" in responses["1"]["data"]
    assert responses["2"]["ok"] is True
    assert responses["3"]["ok"] is True
    assert responses["3"]["data"]["visual_theme"] == "molten"
    assert responses["3"]["data"]["threads"] == 12
    assert responses["4"]["ok"] is True
    assert responses["4"]["data"]["entries"] == []
    assert responses["5"]["ok"] is False
    assert responses["6"]["ok"] is True
