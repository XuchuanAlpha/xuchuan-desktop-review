"""Layer-0 error and user-message helpers (no imports from xuchuan)."""
import copy
import re

_CODE_RE = re.compile(r"^[a-z][a-z0-9_]*$")


def make_error(exc_cls, code, template, /, **params):
    """Build an exception of exc_cls with formatted text plus stable code and raw params."""
    if not isinstance(code, str) or not _CODE_RE.match(code):
        raise ValueError(f"Invalid error code: {code!r}")
    text = template.format(**params)
    error = exc_cls(text)
    error.code = code
    error.params = dict(params)
    return error


def wrap_error(exc_cls, inner):
    """Wrap an inner exception in exc_cls with str(inner), copying code/params only if present."""
    error = exc_cls(str(inner))
    inner_code = getattr(inner, "code", None)
    if inner_code is not None:
        error.code = inner_code
        inner_params = getattr(inner, "params", None)
        error.params = dict(inner_params) if isinstance(inner_params, dict) else {}
    else:
        error.code = None
        error.params = {}
    return error


class UiMessage(str):
    """Immutable str subclass carrying a stable English code and raw parameters."""

    __slots__ = ("code", "params")

    def __new__(cls, text, code, params=None):
        if not isinstance(code, str) or not _CODE_RE.match(code):
            raise ValueError(f"Invalid message code: {code!r}")
        obj = super().__new__(cls, text)
        object.__setattr__(obj, "code", code)
        object.__setattr__(obj, "params", dict(params) if params else {})
        return obj

    def __setattr__(self, name, value):
        raise AttributeError("UiMessage is immutable")

    def __delattr__(self, name):
        raise AttributeError("UiMessage is immutable")

    def __copy__(self):
        return type(self)(str(self), self.code, dict(self.params))

    def __deepcopy__(self, memo):
        copied = type(self)(str(self), self.code, copy.deepcopy(self.params, memo))
        memo[id(self)] = copied
        return copied

    def __reduce__(self):
        return (type(self), (str(self), self.code, dict(self.params)))


def make_message(code, template, /, **params):
    """Build a UiMessage from a whole-sentence str.format template and raw parameters."""
    return UiMessage(template.format(**params), code, params)
