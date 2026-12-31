"""Between phone.py, which Android uses too, and the app: Rules.c passes on only numbers, bytes and JSON."""
import json

import _localflow
import phone


class _Heard:
    def __init__(self, answer):
        self._answer = answer

    def getText(self):
        return self._answer["text"]

    def getStarts(self):
        """When each word began, or None when the model does not say."""
        return self._answer.get("starts")


class _Model:
    def transcribe(self, samples):
        return _Heard(json.loads(_localflow.transcribe(samples)))

    def voice(self, samples):
        return _localflow.voice(samples)


class _Recording:
    def __init__(self, number):
        self._number = number

    def since(self, first):
        return _localflow.since(self._number, int(first))


_listeners = {}


def setup(rules):
    phone.setup(_Model(), rules)


def begin(recording):
    _listeners[recording] = phone.Listener(_Recording(recording))


def cancel(recording):
    listener = _listeners.pop(recording, None)
    if listener:
        listener.cancel()


def finish(recording, app, line_breaks):
    return _listeners.pop(recording).finish(app, line_breaks)


def call(function, arguments):
    return globals()[function](*json.loads(arguments)) or ""
