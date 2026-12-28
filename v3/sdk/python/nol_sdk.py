_nodes = {}


def register(name, fn):
    if name in _nodes:
        raise ValueError(name)
    _nodes[name] = fn


def run(name, value):
    return _nodes[name](value)
