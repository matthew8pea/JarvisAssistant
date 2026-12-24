"""Only one Jarvis at a time. A second launch just shows the first one."""
import socket
import threading

ADDRESS = ("127.0.0.1", 47653)


class Instance:
    def __init__(self, sock) -> None:
        self.sock, self.open = sock, True

    def watch(self, show) -> None:
        def serve():
            while self.open:
                try:
                    caller, _ = self.sock.accept()
                    with caller:
                        caller.settimeout(1)
                        if caller.recv(16) == b"jarvis-show":
                            caller.sendall(b"jarvis")
                            show()
                except OSError:
                    pass  # timeout, or closed while quitting
        self.sock.settimeout(0.5)
        threading.Thread(target=serve, daemon=True).start()

    def release(self) -> None:
        self.open = False
        if self.sock:
            self.sock.close()


def claim(address=ADDRESS):
    """This copy's Instance, or None if Jarvis is already running."""
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        sock.bind(address)
        sock.listen()
        return Instance(sock)
    except OSError:
        sock.close()
    try:
        with socket.create_connection(address, timeout=2) as other:
            other.sendall(b"jarvis-show")
            if other.recv(16) == b"jarvis":
                return None
    except OSError:
        pass
    closed = Instance(None)  # another program has the port: run without the check
    closed.open = False
    closed.watch = lambda show: None
    return closed
