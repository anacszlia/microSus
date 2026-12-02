"""Leitura e montagem de mensagens HTTP/1.1 em bytes, sem framework."""

from __future__ import annotations

from urllib.parse import unquote, urlsplit

STATUS_TEXT = {
    200: "OK",
    201: "Created",
    400: "Bad Request",
    401: "Unauthorized",
    403: "Forbidden",
    404: "Not Found",
    405: "Method Not Allowed",
    409: "Conflict",
    500: "Internal Server Error",
}

MAX_HEADERS = 64 * 1024
MAX_BODY = 1024 * 1024


class HttpError(Exception):
    """Erro de protocolo ou de regra que vira uma resposta HTTP."""

    def __init__(self, status: int, message: str, headers: dict | None = None):
        super().__init__(message)
        self.status = status
        self.message = message
        self.headers = headers or {}


class Request:
    def __init__(self, method: str, path: str, version: str, headers: dict, body: bytes):
        self.method = method
        self.path = path
        self.version = version
        self.headers = headers
        self.body = body

    def header(self, name: str, default: str = "") -> str:
        return self.headers.get(name.lower(), default)


def read_request(conn) -> Request | None:
    """Lê uma requisição completa. None se o cliente fechou sem enviar nada."""
    buffer = b""
    while b"\r\n\r\n" not in buffer:
        chunk = conn.recv(4096)
        if not chunk:
            if buffer:
                raise HttpError(400, "Requisição HTTP incompleta.")
            return None
        buffer += chunk
        if len(buffer) > MAX_HEADERS and b"\r\n\r\n" not in buffer:
            raise HttpError(400, "Cabeçalhos HTTP excedem o tamanho permitido.")

    header_blob, _, rest = buffer.partition(b"\r\n\r\n")
    try:
        header_text = header_blob.decode("iso-8859-1")
    except UnicodeDecodeError as exc:
        raise HttpError(400, "Cabeçalhos HTTP inválidos.") from exc

    lines = header_text.split("\r\n")
    parts = lines[0].split(" ")
    if len(parts) != 3:
        raise HttpError(400, "Linha de requisição inválida. Use: MÉTODO caminho HTTP/1.1")

    method, target, version = parts
    if version not in ("HTTP/1.0", "HTTP/1.1"):
        raise HttpError(400, f"Versão não suportada: {version}")
    if not method.isalpha():
        raise HttpError(400, "Método HTTP inválido.")

    headers: dict[str, str] = {}
    for line in lines[1:]:
        if ":" not in line:
            raise HttpError(400, f"Cabeçalho inválido: {line}")
        name, value = line.split(":", 1)
        name = name.strip()
        if not name:
            raise HttpError(400, "Cabeçalho sem nome.")
        headers[name.lower()] = value.strip()

    length = 0
    if "content-length" in headers:
        raw_length = headers["content-length"]
        if not raw_length.isdigit():
            raise HttpError(400, "Content-Length inválido.")
        length = int(raw_length)
        if length > MAX_BODY:
            raise HttpError(400, "Corpo da requisição excede o limite de 1 MB.")

    body = rest
    while len(body) < length:
        chunk = conn.recv(min(4096, length - len(body)))
        if not chunk:
            raise HttpError(400, "Corpo da requisição incompleto.")
        body += chunk
    body = body[:length]

    parsed = urlsplit(target)
    path = unquote(parsed.path or "/")
    if not path.startswith("/"):
        path = "/" + path
    if len(path) > 1 and path.endswith("/"):
        path = path[:-1]

    return Request(method.upper(), path, version, headers, body)


def build_response(
    status: int,
    body: bytes,
    content_type: str,
    extra_headers: dict | None = None,
) -> bytes:
    """Monta status line, headers e body com CRLF e Content-Length em bytes."""
    reason = STATUS_TEXT.get(status, "OK")
    lines = [
        f"HTTP/1.1 {status} {reason}",
        f"Content-Type: {content_type}",
        f"Content-Length: {len(body)}",
        "Connection: close",
        "Server: MicroSUS",
    ]
    for name, value in (extra_headers or {}).items():
        lines.append(f"{name}: {value}")
    header = ("\r\n".join(lines) + "\r\n\r\n").encode("ascii")
    return header + body
