"""Operation cancellation callbacks; no idle polling or network scheduling."""
from threading import Event, Lock


class CancelEvent(Event):
    def __init__(self):
        super().__init__()
        self._callbacks, self._guard = [], Lock()

    def connect(self, callback):
        with self._guard:
            self._callbacks.append(callback)
            already = self.is_set()
        if already:
            callback()
        def disconnect():
            with self._guard:
                if callback in self._callbacks:
                    self._callbacks.remove(callback)
        return disconnect

    def set(self):
        super().set()
        with self._guard:
            callbacks = list(self._callbacks)
        for callback in callbacks:
            callback()
