"""Unit tests for app/runtime_state.py."""
from __future__ import annotations

import importlib


def _fresh():
    """Перезагружаем модуль, чтобы получить чистые глобалы."""
    import app.runtime_state as mod
    mod._last_monitor_run = None
    mod._last_history_run = None
    return mod


class TestRuntimeState:
    def test_initial_none(self):
        mod = _fresh()
        assert mod.get_last_monitor() is None
        assert mod.get_last_history() is None

    def test_touch_monitor(self):
        from datetime import datetime
        mod = _fresh()
        before = datetime.now()
        mod.touch_monitor()
        after = datetime.now()
        ts = mod.get_last_monitor()
        assert ts is not None
        assert before <= ts <= after

    def test_touch_history(self):
        from datetime import datetime
        mod = _fresh()
        before = datetime.now()
        mod.touch_history()
        after = datetime.now()
        ts = mod.get_last_history()
        assert ts is not None
        assert before <= ts <= after

    def test_touch_monitor_does_not_affect_history(self):
        mod = _fresh()
        mod.touch_monitor()
        assert mod.get_last_history() is None

    def test_touch_history_does_not_affect_monitor(self):
        mod = _fresh()
        mod.touch_history()
        assert mod.get_last_monitor() is None

    def test_double_touch_updates(self):
        from datetime import datetime
        import time
        mod = _fresh()
        mod.touch_monitor()
        ts1 = mod.get_last_monitor()
        time.sleep(0.01)
        mod.touch_monitor()
        ts2 = mod.get_last_monitor()
        assert ts2 >= ts1
