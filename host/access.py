"""Tab-local consent. Rattle still checks the actual launch against the verified catalog."""
import secrets


class Access:
    def __init__(self, manifest):
        self.actions = manifest.get("actions") == 1
        self.modes = ({name: entry["requires"] for name, entry in manifest["modes"].items()}
                      if manifest["protocol"] == 2 else {"calculate": manifest["requires"]})
        self.labels = {mode: manifest.get("modes", {}).get(mode, {}).get("label", mode)
                       for mode in self.modes}
        self.tab = set()
        self.saved = set()
        self.suspended = False
        self.finish()

    @property
    def granted(self):
        return self.tab | (set() if self.suspended else self.saved)

    def sync(self, saved):
        for capability in self.saved - saved:
            self.revoke(capability)
        self.saved = saved.copy()

    def finish(self):
        self.ticket = None
        self.input = None
        self.remaining = []

    def request(self, modes, payload):
        if not self.actions or self.ticket:
            raise ValueError("Another action is pending or this app does not support actions.")
        if (not isinstance(modes, list) or not 1 <= len(modes) <= 64
                or any(not isinstance(m, str) or m not in self.modes for m in modes)
                or len(set(modes)) != len(modes) or not isinstance(payload, str)
                or not 1 <= len(payload.encode()) <= 1024):
            raise ValueError("Invalid native action.")
        return {self.modes[m] for m in modes}

    def allow(self, modes, payload, selected, remember):
        granted = self.request(modes, payload) & selected
        if remember:
            self.tab.update(granted)
        self.remaining = [m for m in modes if self.modes[m] in granted]
        if self.remaining:
            self.ticket = secrets.token_hex(16)
            self.input = payload
        return {"ticket": self.ticket, "modes": list(self.remaining)}

    def revoke(self, capability):
        self.tab.discard(capability)
        self.saved.discard(capability)
        self.remaining = [m for m in self.remaining if self.modes[m] != capability]
        if not self.remaining:
            self.finish()

    def consume(self, mode, payload, ticket):
        if not self.actions:
            if self.modes.get(mode) not in self.granted:
                raise ValueError("Access denied. Choose Native access for this tab.")
        else:
            if (not self.ticket or ticket != self.ticket or self.input != payload
                    or not self.remaining or self.remaining[0] != mode):
                raise ValueError("No matching approval. Request a new action.")
            self.remaining.pop(0)
            if not self.remaining:
                self.finish()
        return self.modes[mode]
