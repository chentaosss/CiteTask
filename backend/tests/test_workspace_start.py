"""只用临时 PostgreSQL 或本机测试套接字，不读取正式工作区。"""
import errno
import os
import socket
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import psycopg
import workspace
from tests.isolated_app import isolated_cluster


class WorkspaceStartTests(unittest.TestCase):
    def test_busy_port_and_available_port(self):
        with socket.socket() as listener:
            listener.bind((workspace.HOST, 0))
            listener.listen()
            port = listener.getsockname()[1]
            with patch.object(workspace, "DB_PORT", port):
                self.assertNotIn(workspace.available_port(), (port, workspace.API_PORT, 5173))
        with patch.object(workspace, "DB_PORT", port):
            self.assertEqual(workspace.available_port(), port)

    def test_reserved_port_and_unrelated_errors(self):
        with patch.object(workspace.socket, "socket") as sock:
            probe = sock.return_value.__enter__.return_value
            probe.bind.side_effect = [PermissionError(errno.EACCES, "excluded"), None, None]
            probe.getsockname.side_effect = [(workspace.HOST, workspace.API_PORT), (workspace.HOST, 46465)]
            self.assertEqual(workspace.available_port(), 46465)
            probe.bind.side_effect = OSError(errno.EIO, "I/O")
            with self.assertRaises(OSError):
                workspace.available_port()

    def test_refuse_mismatched_pid_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            data = Path(tmp)
            for body in ["", "123\nelsewhere\n123\n55173", f"10\n{data}\n1\n99999"]:
                (data/"postmaster.pid").write_text(body, encoding="utf8")
                with self.assertRaises(RuntimeError):
                    workspace.running_instance(data)

    def test_reuse_does_not_stop_running_instance(self):
        with isolated_cluster() as url:
            with psycopg.connect(**url.translate_connect_args(username="user", database="dbname")) as conn:
                data = Path(conn.execute("SHOW data_directory").fetchone()[0]).resolve()
                with patch.object(workspace, "ROOT", data.parent):
                    with workspace.database(os.environ["PG_BIN"]) as port:
                        self.assertEqual(port, url.port)
                    self.assertEqual(conn.execute("SELECT 1").fetchone()[0], 1)
