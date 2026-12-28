# edablo MCP server

Lets your own AI assistant work in your edablo through MCP (Model Context Protocol):
read and change records and files, and with a designer token propose tables, fields
and pages.

It has no access of its own. Every call goes to the edablo API with the **personal
token** of one person (`edpat_...`), and edablo decides what that token may see and
change: the person's role, hidden and read-only fields, row rules. The server never
talks to the database and cannot widen a permission; its own settings only narrow
(read-only, confirm every change).

    python3 -m venv ~/edablo-mcp && ~/edablo-mcp/bin/pip install -r mcp/requirements.txt
    EDABLO_URL=https://edablo.example.com EDABLO_TOKEN=edpat_... ~/edablo-mcp/bin/python mcp/server.py

- `server.py`: the tools, the transport (stdio or streamable HTTP) and the settings;
  its first comment lists every setting.
- `builder.py`: applies a stored proposal step by step and undoes it.
- In the Docker image: `edablo mcp`, compose profile `mcp`.

Guide: [Connect your AI (MCP)](../docs/manual/en/connect-your-ai.md) and
[Designer token](../docs/manual/en/designer-token.md).
Tests: `python3 backend/scripts/test_mcp_server.py`, `test_mcp_t2400.py`, `test_mcp_t2477.py`.

## EDABLO_MCP_ALLOWED_HOSTS (T2400, written down in T2448)

The SDK's host check (DNS-rebinding protection) is OFF until this variable lists the host names the
server is reached by. `localhost`, `127.0.0.1` and `[::1]` (with or without a port) are always allowed.

- **Value:** the public host name(s) your reverse proxy serves the MCP server under, e.g.
  `EDABLO_MCP_ALLOWED_HOSTS=mcp.example.com`. Several hosts: comma separated; `host:port` is
  accepted; `*` switches the check off on purpose. When several instances share one host and differ
  by a secret path, they all get the same value.
- **Where it is set:** the environment of the server process (an env file loaded by your service
  manager, or `environment:` in compose). The start log warns while the variable is unset. The self-hosted
  `docker-compose.yml` passes it on and fills in `EDABLO_DOMAIN` when it is empty (T2514).
- **Apply:** restart the server.
- **Check:** a request with a foreign `Host` header, e.g.
  `curl -s -o /dev/null -w '%{http_code}' -H 'Host: evil.example' http://127.0.0.1:<port>/<path>`,
  must answer 421 once set; the real connector URL must still answer as before.
- With several instances, change ONE first (not the one in use), run the check, then the rest.

## Limits (T2477, T2514)

- **Options of a choice field** are changed here only in a table with up to 50 000 records: the values are copied
  first (`EDABLO_MCP_DATA_DIR`/select-backup). Copies older than 90 days are removed when the next one is written.
- **Every client sends its own token:** the token is checked with edablo before anything is answered, also
  before `initialize` and `tools/list`. The answer is kept for 60 seconds (by hash); every tool call is still
  checked by edablo itself. A refused token gets 401, too many wrong ones 429, edablo not answering 503.
- **`edablo_file_get`:** 20 000 characters of text; a workbook up to 60 MB unpacked and 200 000 rows; a PDF up
  to 200 pages; 20 seconds. A file read only in part says so in the answer.
- **`edablo_history_many`:** 200 records, and at most 200 further pages of history for all of them together. A
  record whose history was not read back to the moment has the source `unknown` and no value.
