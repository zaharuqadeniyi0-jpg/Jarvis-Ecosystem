import pytest
from jarvis_ecosystem.desktop_tools import DesktopTools

def test_desktop_app_allowlist_rejects_arbitrary_commands():
 with pytest.raises(ValueError):DesktopTools().open_app("powershell -Command whoami")

def test_url_tool_rejects_javascript_and_credential_urls():
 tools=DesktopTools()
 with pytest.raises(ValueError):tools.open_url("javascript:alert(1)")
 with pytest.raises(ValueError):tools.open_url("https://user:pass@example.com")
