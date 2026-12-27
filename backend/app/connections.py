"""The connections of the server: `uvicorn --http app.connections:Protocol`, in run.sh and in the Dockerfile. It must hold even without a
proxy in front."""
import resource
import socket

from uvicorn.protocols.http.h11_impl import H11Protocol

PATIENCE = 15  # seconds

_hard = resource.getrlimit(resource.RLIMIT_NOFILE)[1]
resource.setrlimit(resource.RLIMIT_NOFILE, (_hard, _hard))  # one file per connection, and Docker starts with 1024


class Protocol(H11Protocol):
    """h11 and not httptools, which accepts headers without end. And uvicorn waits forever for whoever sends nothing, never finishes
    a request or does not read the answer: a thousand connections like that would take all the files the app can open."""

    def connection_made(self, transport):
        super().connection_made(transport)
        # by itself Linux keeps up to 4 MB: a slow download would look stopped for a minute at a time
        transport.get_extra_info("socket").setsockopt(socket.SOL_SOCKET, socket.SO_SNDBUF, 128 * 1024)
        self.loop.call_later(PATIENCE, self._check, (None, 0))

    def _check(self, before):
        if self not in self.connections:  # closed
            return
        cycle = self.cycle
        working = cycle and not cycle.more_body and not cycle.response_started  # it is our turn, not the visitor's
        now = None if working else (cycle, self.transport.get_write_buffer_size())
        if now and now == before:
            self.transport.abort()
        else:
            self.loop.call_later(PATIENCE, self._check, now)
