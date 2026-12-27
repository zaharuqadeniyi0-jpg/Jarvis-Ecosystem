import pytest
from jarvis_ecosystem.collaboration import AgentMessenger
from jarvis_ecosystem.core import Store

def test_agent_invitation_requires_recipient_response(tmp_path):
 messenger=AgentMessenger(Store(tmp_path/"db.sqlite"))
 invitation=messenger.invite("jarvis","vision","Review architecture","Can you review this proposal?")
 assert invitation["status"]=="pending"
 with pytest.raises(PermissionError):messenger.respond(invitation["id"],"friday","accept")
 accepted=messenger.respond(invitation["id"],"vision","accept","I will review it.")
 assert accepted["status"]=="accepted"
 with pytest.raises(ValueError):messenger.respond(invitation["id"],"vision","decline")

def test_agent_can_propose_new_time(tmp_path):
 messenger=AgentMessenger(Store(tmp_path/"db.sqlite"))
 invitation=messenger.invite("edith","karen","Threat intel sync","Compare findings")
 updated=messenger.respond(invitation["id"],"karen","reschedule","Can we meet later?","2027-01-03T16:00:00Z")
 assert updated["status"]=="reschedule_proposed"
 assert updated["reply_time"]=="2027-01-03T16:00:00Z"
