from __future__ import annotations
import os,platform,subprocess,webbrowser
from urllib.parse import urlparse
from typing import Any

class DesktopTools:
    """Small explicit allowlist of desktop actions; no arbitrary shell execution."""
    def open_app(self,app_id:str)->dict[str,Any]:
        system=platform.system()
        if system=="Windows":
            allowed={"notepad":["notepad.exe"],"calculator":["calc.exe"],"file-manager":["explorer.exe"]}
        elif system=="Darwin":
            allowed={"notepad":["open","-a","TextEdit"],"calculator":["open","-a","Calculator"],"file-manager":["open","-a","Finder"]}
        else:
            allowed={"file-manager":["xdg-open",os.path.expanduser("~")]}
        command=allowed.get(app_id)
        if not command:raise ValueError("Application is not in the approved desktop allowlist")
        subprocess.Popen(command,shell=False,close_fds=True)
        return {"launched":True,"app_id":app_id,"platform":system}

    def open_url(self,url:str)->dict[str,Any]:
        parsed=urlparse(url)
        if parsed.scheme not in {"http","https"} or not parsed.netloc or parsed.username or parsed.password:
            raise ValueError("Only public HTTP or HTTPS URLs are allowed")
        opened=webbrowser.open(url,new=2)
        return {"open_requested":bool(opened),"url":url}
