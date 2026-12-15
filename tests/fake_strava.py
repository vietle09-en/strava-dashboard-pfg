class FakeResp:
    def __init__(self, status=200, data=None, headers=None):
        self.status_code = status
        self._data = data
        self.headers = headers or {}
        self.text = str(data)

    def json(self):
        return self._data


class FakeSession:
    """Trả lời theo hàm route(method, url, kw) -> FakeResp; ghi lại mọi lượt gọi."""

    def __init__(self, route):
        self.route = route
        self.calls = []

    def request(self, method, url, timeout=None, **kw):
        self.calls.append((method, url, kw))
        return self.route(method, url, kw)
