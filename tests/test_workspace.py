import pytest
from jarvis_ecosystem.workspace import Workspace

def test_workspace_lists_and_reads_only_inside_root(tmp_path):
 w=Workspace(tmp_path/"work");(w.root/"notes.txt").write_text("hello",encoding="utf-8")
 assert w.list_files()[0]["name"]=="notes.txt"
 assert w.read_file("notes.txt")["content"]=="hello"

def test_workspace_rejects_parent_traversal(tmp_path):
 w=Workspace(tmp_path/"work")
 with pytest.raises(ValueError):w.read_file("../outside.txt")
 with pytest.raises(ValueError):w.list_files("../../")

def test_workspace_rejects_absolute_paths_and_large_files(tmp_path):
 w=Workspace(tmp_path/"work")
 with pytest.raises(ValueError):w.read_file(str(w.root/"x.txt"))
 (w.root/"large.txt").write_text("x"*200001,encoding="utf-8")
 with pytest.raises(ValueError):w.read_file("large.txt")

def test_workspace_create_is_new_file_only(tmp_path):
 w=Workspace(tmp_path/"work")
 assert w.create_file("new.txt","hello")["created"]
 with pytest.raises(ValueError):w.create_file("new.txt","replace")
 with pytest.raises(ValueError):w.create_file("../escape.txt","bad")

def test_workspace_update_requires_current_hash_and_keeps_backup(tmp_path):
 import hashlib
 w=Workspace(tmp_path/"work");target=w.root/"app.py";target.write_text("print('old')",encoding="utf-8")
 current=hashlib.sha256(target.read_bytes()).hexdigest()
 result=w.update_file("app.py","print('new')",current)
 assert target.read_text(encoding="utf-8")=="print('new')"
 assert (w.root/result["backup"]).read_text(encoding="utf-8")=="print('old')"
 with pytest.raises(ValueError):w.update_file("app.py","stale","0"*64)
