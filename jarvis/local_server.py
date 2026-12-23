"""What Claude Code and the browser talk to: a web server that only this computer can reach."""

from http.server import HTTPServer
from socketserver import TCPServer


class LocalServer(HTTPServer):
    def server_bind(self) -> None:
        """Python looks up its own name in the network here. Nobody needs that name, and for the look a Mac asked the owner whether
        Jarvis may "find devices on local networks"."""
        TCPServer.server_bind(self)
        self.server_name, self.server_port = self.server_address[:2]
