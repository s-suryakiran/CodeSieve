import io
import json

from codesieve.mcp_server import _handle, serve_mcp


def test_initialize_returns_server_info():
    resp = _handle({"jsonrpc": "2.0", "id": 1, "method": "initialize"})
    assert resp["result"]["serverInfo"]["name"] == "codesieve"
    assert "protocolVersion" in resp["result"]


def test_tools_list_includes_compress_context():
    resp = _handle({"jsonrpc": "2.0", "id": 2, "method": "tools/list"})
    tool_names = [t["name"] for t in resp["result"]["tools"]]
    assert "compress_context" in tool_names


def test_unknown_method_returns_error():
    resp = _handle({"jsonrpc": "2.0", "id": 3, "method": "does/not/exist"})
    assert resp["error"]["code"] == -32601


def test_compress_missing_repo_root_returns_error_result():
    resp = _handle({
        "jsonrpc": "2.0", "id": 4,
        "method": "tools/call",
        "params": {"name": "compress_context", "arguments": {}},
    })
    assert resp["result"]["isError"] is True


def test_initialized_notification_returns_nothing():
    assert _handle({"jsonrpc": "2.0", "method": "notifications/initialized"}) is None


def test_serve_mcp_parses_line_delimited_json(python_repo, python_focal):
    req = {
        "jsonrpc": "2.0", "id": 1,
        "method": "tools/call",
        "params": {
            "name": "compress_context",
            "arguments": {
                "repo_root": python_repo,
                "focal_path": python_focal,
                "focal_symbols": ["place_order"],
            },
        },
    }
    stdin = io.StringIO(json.dumps(req) + "\n")
    stdout = io.StringIO()
    serve_mcp(input_stream=stdin, output_stream=stdout)
    out_line = stdout.getvalue().strip()
    resp = json.loads(out_line)
    assert resp["id"] == 1
    assert "result" in resp
    assert not resp["result"].get("isError")
