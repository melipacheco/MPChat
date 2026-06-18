"""
Pruebas automaticas del servidor PMChat.

El archivo compila `servidor.c`, levanta un servidor real en 127.0.0.1:5000
y abre clientes TCP para verificar el protocolo completo.

Ejecutar:

    python3 -m unittest tests/test_pmchat.py -v
"""
import os
import socket
import subprocess
import time
import unittest


ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SERVER_SRC = os.path.join(ROOT, "servidor.c")
SERVER_BIN = os.path.join(ROOT, "servidor_test")
HOST = "127.0.0.1"
PORT = 5000


class ChatClient:
    """Cliente TCP minimo usado por las pruebas."""

    def __init__(self):
        self.sock = socket.create_connection((HOST, PORT), timeout=2)
        self.sock.settimeout(2)

    def close(self):
        try:
            self.sock.close()
        except OSError:
            pass

    def send_line(self, text):
        self.sock.sendall((text + "\n").encode("utf-8"))

    def recv_line(self):
        data = bytearray()
        while not data.endswith(b"\n"):
            chunk = self.sock.recv(1)
            if not chunk:
                break
            data.extend(chunk)
        return data.decode("utf-8").rstrip("\n")

    def recv_exact(self, size):
        data = bytearray()
        while len(data) < size:
            chunk = self.sock.recv(size - len(data))
            if not chunk:
                break
            data.extend(chunk)
        return bytes(data)


class PMChatServerTest(unittest.TestCase):
    """Casos de prueba del protocolo PMChat."""

    @classmethod
    def setUpClass(cls):
        subprocess.run(
            ["gcc", "-Wall", "-Wextra", "-pedantic", SERVER_SRC, "-o", SERVER_BIN],
            cwd=ROOT,
            check=True,
        )

    def setUp(self):
        self.server = subprocess.Popen(
            [SERVER_BIN],
            cwd=ROOT,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.PIPE,
        )
        self.clients = []
        self._wait_until_accepting_connections()

    def tearDown(self):
        for client in self.clients:
            client.close()
        self.server.terminate()
        try:
            self.server.wait(timeout=2)
        except subprocess.TimeoutExpired:
            self.server.kill()
            self.server.wait(timeout=2)
        if self.server.stderr:
            self.server.stderr.close()

    def _wait_until_accepting_connections(self):
        deadline = time.time() + 3
        last_error = None
        while time.time() < deadline:
            if self.server.poll() is not None:
                stderr = self.server.stderr.read().decode("utf-8", errors="replace")
                raise RuntimeError(f"El servidor termino antes de aceptar conexiones: {stderr}")
            try:
                probe = socket.create_connection((HOST, PORT), timeout=0.2)
                probe.close()
                time.sleep(0.05)
                if self.server.poll() is not None:
                    stderr = self.server.stderr.read().decode("utf-8", errors="replace")
                    raise RuntimeError(f"El servidor no pudo iniciar correctamente: {stderr}")
                return
            except OSError as exc:
                last_error = exc
                time.sleep(0.05)
        raise RuntimeError(f"El servidor no acepto conexiones: {last_error}")

    def client(self):
        client = ChatClient()
        self.clients.append(client)
        return client

    def login(self, username):
        client = self.client()
        client.send_line(f"CONNECT|{username}")
        self.assertEqual("OK|Bienvenido", client.recv_line())
        return client

    def test_connect_and_quit(self):
        meli = self.client()
        meli.send_line("CONNECT|Meli")
        self.assertEqual("OK|Bienvenido", meli.recv_line())

        meli.send_line("QUIT")
        self.assertEqual("BYE", meli.recv_line())

    def test_rejects_duplicate_usernames(self):
        self.login("Meli")

        duplicate = self.client()
        duplicate.send_line("CONNECT|Meli")
        self.assertEqual("ERROR|Usuario existente", duplicate.recv_line())

    def test_list_uses_users_response_from_readme_and_report(self):
        meli = self.login("Meli")
        self.login("Juan")

        meli.send_line("LIST")
        response = meli.recv_line()

        self.assertTrue(
            response.startswith("USERS|"),
            f"LIST debe responder USERS|..., pero respondio: {response}",
        )
        self.assertEqual({"Meli", "Juan"}, set(response.removeprefix("USERS|").split(",")))

    def test_message_is_forwarded_to_destination(self):
        meli = self.login("Meli")
        juan = self.login("Juan")

        meli.send_line("MSG|Juan|Hola como estas?")
        self.assertEqual("MSG|Meli|Hola como estas?", juan.recv_line())

    def test_message_to_unknown_user_returns_error(self):
        meli = self.login("Meli")

        meli.send_line("MSG|Ana|Hola")
        self.assertEqual("ERROR|Usuario no encontrado", meli.recv_line())

    def test_commands_before_connect_are_rejected(self):
        anonymous = self.client()
        juan = self.login("Juan")

        anonymous.send_line("MSG|Juan|No deberia llegar")
        try:
            response = anonymous.recv_line()
        except socket.timeout:
            self.fail("El servidor no rechazo el comando enviado antes de CONNECT")

        self.assertEqual("ERROR|Comando invalido", response)

        with self.assertRaises(socket.timeout):
            juan.recv_line()

    def test_invalid_command_returns_error(self):
        meli = self.login("Meli")

        meli.send_line("HOLA")
        self.assertEqual("ERROR|Comando invalido", meli.recv_line())

    def test_file_transfer_ready_metadata_and_bytes(self):
        meli = self.login("Meli")
        juan = self.login("Juan")
        payload = b"contenido de prueba\nbinario\x00fin"

        meli.send_line(f"FILE|Juan|prueba.bin|{len(payload)}")
        self.assertEqual("READY", meli.recv_line())

        meli.sock.sendall(payload)

        self.assertEqual(f"FILE|Meli|prueba.bin|{len(payload)}", juan.recv_line())
        self.assertEqual(payload, juan.recv_exact(len(payload)))

    def test_file_transfer_accepts_header_and_bytes_together(self):
        meli = self.login("Meli")
        juan = self.login("Juan")
        payload = b"archivo enviado junto con el encabezado"

        meli.sock.sendall(f"FILE|Juan|junto.bin|{len(payload)}\n".encode("utf-8") + payload)

        self.assertEqual("READY", meli.recv_line())
        self.assertEqual(f"FILE|Meli|junto.bin|{len(payload)}", juan.recv_line())
        self.assertEqual(payload, juan.recv_exact(len(payload)))

    def test_file_transfer_large_payload(self):
        meli = self.login("Meli")
        juan = self.login("Juan")
        payload = bytes([i % 256 for i in range(20000)])

        meli.send_line(f"FILE|Juan|grande.bin|{len(payload)}")
        self.assertEqual("READY", meli.recv_line())
        meli.sock.sendall(payload)

        self.assertEqual(f"FILE|Meli|grande.bin|{len(payload)}", juan.recv_line())
        self.assertEqual(payload, juan.recv_exact(len(payload)))

    def test_file_invalid_fields_return_error(self):
        meli = self.login("Meli")

        for command in [
            "FILE||foto.jpg|10",
            "FILE|Juan||10",
            "FILE|Juan|foto.jpg|0",
            "FILE|Juan|foto.jpg|abc",
        ]:
            with self.subTest(command=command):
                meli.send_line(command)
                self.assertEqual("ERROR|Comando invalido", meli.recv_line())

    def test_file_to_unknown_user_returns_error(self):
        meli = self.login("Meli")

        meli.send_line("FILE|Ana|foto.jpg|10")
        self.assertEqual("ERROR|Usuario no encontrado", meli.recv_line())


if __name__ == "__main__":
    unittest.main(verbosity=2)
