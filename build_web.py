"""Copy the trained numbers, rules and demo loans into web/, so the page also works without the server."""
import json
from pathlib import Path

HERE = Path(__file__).parent
read = lambda name: json.loads((HERE / "data" / name).read_text(encoding="utf-8"))
model = read("real_model.json")
small = dict(ensure_ascii=False, separators=(",", ":"))
(HERE / "web/model.json").write_text(json.dumps({"rules": read("rules.json"), "risk": model["risk"], "results": read("results.json"), "real_results": read("real_results.json"), "pdf_results": read("pdf_results.json")}, **small), encoding="utf-8")
(HERE / "web/real.json").write_text(json.dumps({"pattern": model["pattern"], "loans": read("real_loans.json")}, **small), encoding="utf-8")
print("web/model.json and web/real.json are up to date")
