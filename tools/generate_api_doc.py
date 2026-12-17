"""Write docs/api.md from the live OpenAPI document (always matches the code)."""

from app.main import app

spec = app.openapi()
rows = []
for path, item in spec["paths"].items():
    for method, op in item.items():
        rows.append((op.get("tags", ["-"])[0], method.upper(), path, op.get("summary", ""),
                     (op.get("description") or "").split("\n")[0]))
rows.sort()
lines = ["# PayLink REST API", "",
         f"{len(rows)} endpoints, documented with OpenAPI. Interactive documentation: `http://localhost:8000/docs`.", "",
         "Authentication is simulated with two headers: `X-Role` (customer, agent, admin, support) and "
         "`X-Actor-Id`. Payments require an `Idempotency-Key` header.", "",
         "| Module | Method | Path | Notes |", "|---|---|---|---|"]
for tag, method, path, summary, desc in rows:
    lines.append(f"| {tag} | {method} | `{path}` | {desc or summary} |")
open("docs/api.md", "w").write("\n".join(lines) + "\n")
print(len(rows), "endpoints written to docs/api.md")
