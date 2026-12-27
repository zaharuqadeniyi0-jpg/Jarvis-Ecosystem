from __future__ import annotations
import re
from pathlib import Path
from typing import Any
from .workspace import Workspace

RULES=[
 ("PY-EVAL","high",re.compile(r"\beval\s*\("),"Dynamic evaluation can execute untrusted input."),
 ("PY-EXEC","high",re.compile(r"\bexec\s*\("),"Dynamic execution can execute untrusted input."),
 ("PY-PICKLE","high",re.compile(r"\bpickle\.(loads|load)\s*\("),"Unpickling untrusted data can execute code."),
 ("PY-SHELL","high",re.compile(r"subprocess\.(run|Popen|call)\s*\([^\n]*shell\s*=\s*True"),"Shell invocation with interpolated input can enable command injection."),
 ("TLS-VERIFY","medium",re.compile(r"verify\s*=\s*False"),"TLS certificate verification is disabled."),
 ("WEAK-HASH","medium",re.compile(r"hashlib\.(md5|sha1)\s*\("),"MD5/SHA-1 are unsuitable for security-sensitive integrity or password hashing."),
 ("HARDCODED-SECRET","high",re.compile(r"(?i)(api[_-]?key|secret|password|token)\s*=\s*['\"][A-Za-z0-9_\-]{12,}['\"]"),"Possible hard-coded credential; verify whether this is a real secret."),
 ("SQL-FSTRING","medium",re.compile(r"(?i)(execute|executemany)\s*\(\s*f['\"]"),"SQL f-string may allow injection; prefer parameterized queries."),
]

class WorkspaceSecurityScanner:
    """Bounded heuristic source scanner. Findings require human validation."""
    def __init__(self,workspace:Workspace):self.workspace=workspace
    def scan_file(self,path:str)->dict[str,Any]:
        data=self.workspace.read_file(path);findings=[]
        for line_number,line in enumerate(data["content"].splitlines(),1):
            for rule,severity,pattern,description in RULES:
                if pattern.search(line):
                    findings.append({"rule":rule,"severity":severity,"line":line_number,"description":description,"excerpt":line.strip()[:240]})
        return {"path":data["path"],"bytes":data["bytes"],"findings":findings,"scanner":"heuristic-static-v1","limitations":"Heuristic checks only; not a full SAST, dependency audit or penetration test."}
    def scan_workspace(self,path:str=".")->dict[str,Any]:
        root=self.workspace.root if path=="." else self.workspace._resolve(path)
        if not root.exists() or not root.is_dir():raise ValueError("Workspace directory does not exist")
        skip={".git",".venv","node_modules","__pycache__",".jarvis-backups"}
        files=[]
        for item in root.rglob("*"):
            if any(part in skip or part.startswith(".") for part in item.relative_to(root).parts):continue
            if item.is_file() and item.suffix.lower() in {".py",".js",".jsx",".ts",".tsx",".rs",".go",".java",".php",".rb",".sh",".ps1",".sql",".yml",".yaml",".json"}:
                if item.stat().st_size<=100_000:files.append(item)
            if len(files)>=300:break
        results=[]
        for item in files:
            relative=str(item.relative_to(self.workspace.root)).replace("\\","/")
            results.append(self.scan_file(relative))
        findings=[{"path":r["path"],**f} for r in results for f in r["findings"]]
        return {"files_scanned":len(results),"finding_count":len(findings),"findings":findings,"scanner":"heuristic-static-v1","limitations":"Heuristic checks only; not a full SAST, dependency audit or penetration test."}
