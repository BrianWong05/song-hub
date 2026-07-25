from songhub.session import write_netscape


class FakeSessionCapturer:
    """Stands in for Chrome at the SessionCapturer seam (#25).

    Writes a real Netscape file through the production writer, so tests exercise
    the same format yt-dlp will read. No test launches a browser.
    """

    def __init__(self, succeeds=True, names=("SID", "__Secure-1PSID"), on_capture=None):
        self.succeeds = succeeds
        self.names = names
        self.on_capture = on_capture
        self.calls = []
        self.closed = False

    def close(self):
        self.closed = True

    def capture(self, cookies_path, *, headless, timeout):
        self.calls.append({"headless": headless, "timeout": timeout})
        if self.on_capture is not None:
            self.on_capture(self)
        if not self.succeeds:
            return False
        write_netscape(cookies_path, [
            {"name": name, "value": f"secret-{name}", "domain": ".youtube.com",
             "path": "/", "secure": True, "expires": 2000000000}
            for name in self.names
        ])
        return True

    @property
    def headless_calls(self):
        return [call for call in self.calls if call["headless"]]

    @property
    def visible_calls(self):
        return [call for call in self.calls if not call["headless"]]
