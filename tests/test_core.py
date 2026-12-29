from jarvis_ecosystem.core import Council, Phase, Guardian, Risk, Store, ToolGateway, Tool, Trust


def test_sqlite_uses_wal_and_busy_timeout(tmp_path):
    store = Store(tmp_path / "state.sqlite")
    assert store.db.execute("PRAGMA journal_mode").fetchone()[0].lower() == "wal"
    assert store.db.execute("PRAGMA busy_timeout").fetchone()[0] == 5000


def test_audit_chain_detects_tampering(tmp_path):
    s=Store(tmp_path/"state.sqlite");s.audit("test",{"ok":True});assert s.verify_audit()
    s.db.execute("UPDATE audit SET event_json='{}' WHERE seq=1");s.db.commit();assert not s.verify_audit()


def test_approval_is_exact_and_single_use(tmp_path):
    s=Store(tmp_path/"state.sqlite");g=Guardian();gw=ToolGateway(s,g)
    gw.register(Tool("mail.send",Risk.IRREVERSIBLE,lambda recipient:{"sent_to":recipient}))
    assert gw.invoke("mail.send",{"recipient":"a@example.test"},"jarvis")["approval_required"]
    a=g.request("mail.send",{"recipient":"a@example.test"})
    assert not gw.invoke("mail.send",{"recipient":"b@example.test"},"jarvis",approval_id=a.id)["success"]
    assert gw.invoke("mail.send",{"recipient":"a@example.test"},"jarvis",approval_id=a.id)["success"]
    assert not gw.invoke("mail.send",{"recipient":"a@example.test"},"jarvis",approval_id=a.id)["success"]


def test_emergency_stop_blocks_every_tool(tmp_path):
    s=Store(tmp_path/"state.sqlite");g=Guardian();gw=ToolGateway(s,g)
    gw.register(Tool("status",Risk.READ,lambda:"ok"));g.stop()
    assert not gw.invoke("status",{},"jarvis")["success"]


def test_council_proposals_hidden_until_blind_review(tmp_path):
    s=Store(tmp_path/"state.sqlite");c=Council(s);x=c.create("Design the system",["jarvis","vision"])
    c.advance(x["id"],Phase.INDEPENDENT_PROPOSAL);c.submit(x["id"],"jarvis","Proposal A")
    try:c.proposals(x["id"]);assert False
    except ValueError:pass
    c.advance(x["id"],Phase.BLIND_REVIEW);assert len(c.proposals(x["id"]))==1


def test_external_memory_is_staged(tmp_path):
    s=Store(tmp_path/"state.sqlite");mid=s.remember("edith","Unverified claim",Trust.EXTERNAL)
    assert s.db.execute("SELECT status FROM memory WHERE id=?",(mid,)).fetchone()["status"]=="pending_review"
    assert s.recall("edith")==[]
