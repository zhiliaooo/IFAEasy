_MISSING = object()


class FakeClient:
    def __init__(self, handlers=None):
        self.handlers = handlers or {}
        self.calls = []

    def call(self, service, method, data=None, timeout=60.0):
        data = data or {}
        self.calls.append((service, method, data))
        h = self.handlers.get((service, method), _MISSING)
        if h is _MISSING:
            raise AssertionError("unexpected call %s/%s %r" % (service, method, data))
        if callable(h):
            return h(data)
        if isinstance(h, list):
            return h.pop(0)
        return h

    def describe(self, service=None, method=None, message=None, enum=None):
        self.calls.append(("describe", {"service": service, "method": method, "message": message, "enum": enum}))
        return {"described": True}
