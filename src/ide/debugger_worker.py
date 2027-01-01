import bdb, hashlib, io, json, linecache, math, os, re, sys, signal, threading

# Preserve private protocol descriptors and disconnect ordinary script I/O.
reader = os.fdopen(os.dup(0), 'rb')
writer = os.fdopen(os.dup(1), 'wb', buffering=0)
with open(os.devnull, 'r+b') as null:
    for fd in (0, 1, 2):
        os.dup2(null.fileno(), fd)

SENSITIVE = re.compile(r'pass|secret|token|credential|cookie|auth|api_?key|private|session|bearer|access_?key', re.I)


def send(event, **data):
    raw = json.dumps(dict(event=event, **data), ensure_ascii=True, allow_nan=False, separators=(',', ':')).encode('ascii') + b'\n'
    if len(raw) > 65536:
        raise RuntimeError
    view = memoryview(raw)
    while view:
        view = view[writer.write(view):]


def receive(limit):
    raw = reader.readline(limit + 1)
    if not raw.endswith(b'\n') or len(raw) > limit:
        raise EOFError
    return json.loads(raw.decode('ascii'))


def primitives(frame):
    result = {}
    values=frame.f_locals
    if not (frame.f_code.co_flags & 1 or type(values) is dict):return result
    for index, (key, value) in enumerate(values.items()):
        if index >= 256 or len(result) >= 24:
            break
        if type(key) is not str or len(key) > 64 or not key.isascii() or not key.isidentifier() or key.startswith('__') or SENSITIVE.search(key):
            continue
        if value is None or type(value) is bool or (type(value) is int and value.bit_length() <= 128):
            result[key] = value
        elif type(value) is float and math.isfinite(value):
            result[key] = value
        elif type(value) is str:
            result[key] = '[redacted]'
    return result


class Debugger(bdb.Bdb):
    def __init__(self, filename, points):
        super().__init__()
        self.filename = filename
        self.first = True
        for line in points:
            if self.set_break(filename, line):
                raise ValueError

    def dispatch_call(self, frame, arg):
        if frame.f_code.co_filename != self.filename:
            return None
        return super().dispatch_call(frame, arg)

    def user_line(self, frame):
        if frame.f_code.co_filename != self.filename:
            return
        if self.first:
            self.first = False
            if self.breaks and not self.get_break(self.filename, frame.f_lineno):
                self.set_continue()
                return
        stack, current = [], frame
        while current is not None and len(stack) < 16:
            if current.f_code.co_filename == self.filename and current.f_lineno > 0:
                name = current.f_code.co_name
                stack.append({'function': name if len(name) <= 64 and name.isascii() else '?',
                              'line': current.f_lineno, 'locals': primitives(current)})
            current = current.f_back
        if not stack:
            return
        send('paused', stack=stack)
        command = receive(256)['command']
        if command == 'continue':
            self.set_continue()
        elif command == 'step_in':
            self.set_step()
        elif command == 'step_over':
            self.set_next(frame)
        else:
            self.set_quit()

    def user_return(self, frame, value):
        if self.stopframe is frame:
            self.set_step()


def main():
    filename = None
    try:
        config = receive(1024 * 1024)
        # Backup watchdog if the host disappears; expected normal timeout is host-owned.
        def emergency_stop():
            if os.name!='nt':os.killpg(os.getpgrp(),signal.SIGKILL)
            else:os._exit(124)
        watchdog=threading.Timer(config['timeout_seconds'],emergency_stop);watchdog.daemon=True;watchdog.start()
        filename, source = config['filename'], config['source']
        raw = source.encode('utf-8', 'strict')
        if len(raw) > 128 * 1024 or hashlib.sha256(raw).hexdigest() != config['sha256']:
            raise ValueError
        source = source.removeprefix('\ufeff').replace('\r\n', '\n').replace('\r', '\n')
        code = compile(source, filename, 'exec', dont_inherit=True)
        entry=(len(raw),None,io.StringIO(source).readlines(),filename)
        linecache.cache[filename]=entry
        linecache.cache[os.path.normcase(os.path.abspath(filename))]=entry
        debugger = Debugger(filename, config['breakpoints'])
        sys.argv = [filename]
        sys.path.insert(0, os.path.dirname(filename))
        namespace = {'__name__': '__main__', '__file__': filename, '__package__': None, '__spec__': None}
        debugger.reset();sys.settrace(debugger.trace_dispatch)
        try:exec(code,namespace,namespace)
        finally:sys.settrace(None)
    except SystemExit as exc:
        if exc.code is None or (type(exc.code) is int and exc.code==0):send("finished")
        else:send("error",**{"class":"SystemExit","line":None})
    except BaseException as exc:
        line = exc.lineno if isinstance(exc, SyntaxError) and exc.filename == filename else None
        tb = exc.__traceback__
        while tb is not None:
            if tb.tb_frame.f_code.co_filename == filename:
                line = tb.tb_lineno
            tb = tb.tb_next
        send('error', **{'class': type(exc).__name__[:64], 'line': line})
    else:
        send('finished')


if __name__ == '__main__':
    main()
