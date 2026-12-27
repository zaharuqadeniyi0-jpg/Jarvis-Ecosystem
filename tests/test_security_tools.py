from jarvis_ecosystem.security_tools import WorkspaceSecurityScanner
from jarvis_ecosystem.workspace import Workspace

def test_security_scanner_reports_basic_source_patterns(tmp_path):
 w=Workspace(tmp_path/"work");(w.root/"app.py").write_text("import subprocess\nsubprocess.run(user_input, shell=True)\neval(data)\n",encoding="utf-8")
 report=WorkspaceSecurityScanner(w).scan_file("app.py")
 assert {x["rule"] for x in report["findings"]}>={"PY-EVAL","PY-SHELL"}
 assert report["scanner"]=="heuristic-static-v1"

def test_security_scanner_is_limited_to_workspace(tmp_path):
 w=Workspace(tmp_path/"work");scanner=WorkspaceSecurityScanner(w)
 (w.root/"safe.py").write_text("print('hello')",encoding="utf-8")
 report=scanner.scan_workspace()
 assert report["files_scanned"]==1
 assert report["finding_count"]==0
