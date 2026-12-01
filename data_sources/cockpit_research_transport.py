"""No-disk bounded pipe reader for the cockpit's opt-in curl transport."""
import os
import selectors
import subprocess
import time


def bounded_curl(command, request_body, *, timeout, max_response_bytes):
    """Count curl's decoded stdout, discard stderr, and always reap the child.

    ``curl --compressed`` decodes before writing stdout; this limit therefore
    also bounds compression expansion. No temporary files or worker threads.
    """
    body = request_body.encode('utf-8')
    if len(body) > 65536:
        raise RuntimeError('REQUEST_TOO_LARGE')
    deadline = time.monotonic() + timeout
    process = subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                               stderr=subprocess.DEVNULL, close_fds=True)
    output = bytearray()
    offset = 0
    try:
        with selectors.DefaultSelector() as selector:
            os.set_blocking(process.stdin.fileno(), False)
            os.set_blocking(process.stdout.fileno(), False)
            selector.register(process.stdin, selectors.EVENT_WRITE, 'input')
            selector.register(process.stdout, selectors.EVENT_READ, 'output')
            while selector.get_map():
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    raise RuntimeError('TIMEOUT')
                events = selector.select(remaining)
                if not events:
                    raise RuntimeError('TIMEOUT')
                for key, _ in events:
                    if key.data == 'input':
                        try:
                            offset += os.write(key.fd, body[offset:offset + 4096])
                        except BlockingIOError:
                            continue
                        if offset == len(body):
                            selector.unregister(key.fileobj)
                            key.fileobj.close()
                    else:
                        try:
                            chunk = os.read(key.fd, min(65536, max_response_bytes - len(output) + 1))
                        except BlockingIOError:
                            continue
                        if not chunk:
                            selector.unregister(key.fileobj)
                            key.fileobj.close()
                            continue
                        if len(output) + len(chunk) > max_response_bytes:
                            raise RuntimeError('RESPONSE_TOO_LARGE')
                        output.extend(chunk)
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise RuntimeError('TIMEOUT')
        try:
            code = process.wait(timeout=remaining)
        except subprocess.TimeoutExpired:
            raise RuntimeError('TIMEOUT') from None
        if code != 0:
            raise RuntimeError('SOURCE_UNAVAILABLE')
        return output.decode('utf-8')
    except (OSError, UnicodeError):
        raise RuntimeError('SOURCE_UNAVAILABLE') from None
    finally:
        if process.poll() is None:
            process.terminate()
            try:
                process.wait(timeout=.2)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait()
        for pipe in (process.stdin, process.stdout):
            if not pipe.closed:
                pipe.close()
