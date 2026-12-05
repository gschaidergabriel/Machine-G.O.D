"""Self-healing supervisor and provider fallback chain (stdlib only)."""
import os


class AllFailed(Exception):
    def __init__(self, errors):
        self.errors = errors
        super().__init__(str(errors))


class Supervisor:
    def __init__(self, components, clock, flags, log):
        self.components = components
        self.clock = clock
        self.flags = flags
        self.log = log

        self._handles = {}
        self._restart_count = {name: 0 for name in components}
        self._next_restart_time = {name: 0.0 for name in components}
        self._backoff = {name: 1.0 for name in components}
        self._given_up = {name: False for name in components}
        self._last_restart_time = {name: 0.0 for name in components}
        self._last_observed_alive_time = {name: 0.0 for name in components}
        self._heartbeat_time = {name: 0.0 for name in components}
        self._started = False

    def _check_blocked(self):
        return os.path.exists(self.flags.get("voice_blocked", ""))

    def _check_heal_off(self):
        return os.path.exists(self.flags.get("heal_off", ""))

    def _is_stale(self, name, stale_s=30.0):
        hb = self._heartbeat_time.get(name, 0.0)
        return hb > 0 and (self.clock() - hb) >= stale_s

    def tick(self):
        actions = []
        now = self.clock()

        if self._check_heal_off():
            for name in self.components:
                actions.append({"component": name, "action": "skip_off", "delay": 0.0})
                self.log({"component": name, "action": "skip_off"})
            return actions

        if self._check_blocked():
            for name in self.components:
                actions.append({"component": name, "action": "skip_blocked", "delay": 0.0})
                self.log({"component": name, "action": "skip_blocked"})
            return actions

        if not self._started:
            for name, comp in self.components.items():
                handle = comp["start"]()
                self._handles[name] = handle
                self._last_observed_alive_time[name] = now
                actions.append({"component": name, "action": "start", "delay": 0.0})
                self.log({"component": name, "action": "start"})
            self._started = True
            return actions

        for name, comp in self.components.items():
            if self._given_up[name]:
                continue

            handle = self._handles.get(name)
            alive = handle is not None and comp["alive"](handle)

            if self._is_stale(name):
                alive = False

            if alive:
                self._last_observed_alive_time[name] = now
                if self._restart_count[name] and now - self._last_restart_time[name] >= 60.0:
                    self._restart_count[name] = 0
                    self._backoff[name] = 1.0
                continue

            if not alive:
                if now >= self._next_restart_time[name]:
                    handle = comp["start"]()
                    self._handles[name] = handle
                    self._last_restart_time[name] = now
                    delay = self._backoff[name]
                    self._next_restart_time[name] = now + delay
                    self._restart_count[name] += 1
                    self._backoff[name] = min(self._backoff[name] * 2, 60.0)
                    actions.append({"component": name, "action": "restart", "delay": delay})
                    self.log({"component": name, "action": "restart", "delay": delay})

                    if self._restart_count[name] >= 5:
                        self._given_up[name] = True
                        actions.append({"component": name, "action": "give_up", "delay": 0.0})
                        self.log({"component": name, "action": "give_up"})
        return actions

    def heartbeat(self, name):
        if name in self._heartbeat_time:
            self._heartbeat_time[name] = self.clock()

    def reset(self, name):
        if name in self._given_up:
            self._given_up[name] = False
            self._restart_count[name] = 0
            self._backoff[name] = 1.0
            self._next_restart_time[name] = self.clock()
            self._last_observed_alive_time[name] = self.clock()
            self._last_restart_time[name] = self.clock()

    def state(self):
        comp_states = {}
        for name in self.components:
            if self._given_up[name]:
                status = "given_up"
            elif self._handles.get(name) and self.components[name]["alive"](self._handles[name]):
                status = "up"
            else:
                status = "down"
            comp_states[name] = {"status": status, "restarts": self._restart_count[name]}

        critical_given_up = [name for name, c in self.components.items() if c["critical"] and self._given_up[name]]
        stt_given = "stt" in critical_given_up
        vad_given = "vad" in critical_given_up
        tts_given = "tts" in critical_given_up

        if not critical_given_up:
            mode = "live"
        elif stt_given or tts_given:
            mode = "text_only"
        elif vad_given:
            mode = "push_to_talk"
        else:
            mode = "text_only"

        return {"mode": mode, "components": comp_states}


class FallbackChain:
    def __init__(self, providers, clock, base_cooldown=5.0, max_cooldown=300.0):
        self.providers = providers
        self.clock = clock
        self.base_cooldown = base_cooldown
        self.max_cooldown = max_cooldown
        self._cooldown = {name: 0.0 for name, _ in providers}
        self._backoff = {name: base_cooldown for name, _ in providers}

    def call(self, *args, **kwargs):
        now = self.clock()
        errors = []

        for name, fn in self.providers:
            if now < self._cooldown.get(name, 0.0):
                continue
            try:
                result = fn(*args, **kwargs)
                self._backoff[name] = self.base_cooldown
                self._cooldown[name] = 0.0
                return (name, result)
            except Exception as e:
                errors.append((name, e))
                self._cooldown[name] = now + self._backoff[name]
                self._backoff[name] = min(self._backoff[name] * 2, self.max_cooldown)

        raise AllFailed(errors)
