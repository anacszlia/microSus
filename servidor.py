"""MicroSUS — servidor HTTP de fila de pronto-socorro sobre sockets TCP.

Sem framework HTTP: o parser está em protocolo.py e o estado em pronto_socorro.py.

Uso:
    python3 servidor.py
    python3 servidor.py 8080
    python3 servidor.py --sem-auth          # desliga o bônus de login
    python3 servidor.py 8080 --sem-auth

Com autenticação (padrão, bônus):
    POST /login  {"usuario": "admin", "senha": "admin123"}
    Demais POST exigem  Authorization: <chave>
"""

from __future__ import annotations

import json
import re
import secrets
import socket
import sys
import threading
import traceback

from protocolo import HttpError, Request, build_response, read_request
from pronto_socorro import PRIORIDADES, ProntoSocorro

USUARIO = "admin"
SENHA = "admin123"
HOST = "0.0.0.0"

hospital = ProntoSocorro()
sessoes: set[str] = set()
sessoes_lock = threading.Lock()
auth_obrigatoria = True


def json_body(obj) -> bytes:
    return json.dumps(obj, ensure_ascii=False, indent=2).encode("utf-8")


def send(conn, status: int, body: bytes, content_type: str, headers: dict | None = None) -> int:
    conn.sendall(build_response(status, body, content_type, headers))
    return status


def send_json(conn, status: int, obj, headers: dict | None = None) -> int:
    return send(conn, status, json_body(obj), "application/json; charset=utf-8", headers)


def send_html(conn, html: str) -> int:
    return send(conn, 200, html.encode("utf-8"), "text/html; charset=utf-8")


def erro_json(status: int, mensagem: str, headers: dict | None = None) -> HttpError:
    return HttpError(status, mensagem, headers)


def ler_json(req: Request) -> dict:
    if not req.body:
        raise erro_json(400, "Corpo da requisição ausente. Envie um JSON.")
    try:
        texto = req.body.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise erro_json(400, "Corpo da requisição não está em UTF-8.") from exc
    try:
        data = json.loads(texto)
    except json.JSONDecodeError as exc:
        raise erro_json(400, "JSON inválido.") from exc
    if not isinstance(data, dict):
        raise erro_json(400, "O corpo deve ser um objeto JSON.")
    return data


def texto_obrigatorio(data: dict, campo: str) -> str:
    if campo not in data:
        raise erro_json(400, f"Campo obrigatório ausente: {campo}.")
    valor = data[campo]
    if not isinstance(valor, str):
        raise erro_json(400, f"Campo '{campo}' deve ser texto.")
    valor = valor.strip()
    if not valor:
        raise erro_json(400, f"Campo '{campo}' não pode ser vazio.")
    return valor


def exigir_autenticacao(req: Request) -> None:
    if not auth_obrigatoria:
        return
    header = req.header("authorization")
    chave = header[7:].strip() if header.lower().startswith("bearer ") else header.strip()
    with sessoes_lock:
        valida = chave in sessoes and chave != ""
    if not valida:
        raise erro_json(
            401,
            "Não autorizado. Faça POST /login e envie a chave no header Authorization.",
        )


def rota_login(conn, req: Request) -> None:
    data = ler_json(req)
    usuario = texto_obrigatorio(data, "usuario")
    senha = texto_obrigatorio(data, "senha")
    if usuario != USUARIO or senha != SENHA:
        raise erro_json(403, "Credenciais inválidas.")
    chave = secrets.token_hex(6)
    with sessoes_lock:
        sessoes.add(chave)
    return send_json(conn, 200, {"chave": chave})


def rota_cadastrar(conn, req: Request) -> None:
    exigir_autenticacao(req)
    data = ler_json(req)
    nome = texto_obrigatorio(data, "nome")
    sintoma = texto_obrigatorio(data, "sintoma")
    prioridade = texto_obrigatorio(data, "prioridade").lower()
    if prioridade not in PRIORIDADES:
        raise erro_json(400, "Prioridade inválida. Use vermelho, amarelo ou verde.")
    paciente = hospital.cadastrar(nome, sintoma, prioridade)
    return send_json(conn, 201, paciente.to_dict())


def rota_consultar(conn, paciente_id: int) -> None:
    paciente = hospital.buscar(paciente_id)
    if paciente is None:
        raise erro_json(404, "Paciente não encontrado.")
    return send_json(conn, 200, paciente.to_dict())


def rota_fila(conn) -> int:
    return send_html(conn, render_fila(hospital.fila()))


def rota_chamar(conn, req: Request) -> None:
    exigir_autenticacao(req)
    paciente = hospital.chamar()
    if paciente is None:
        raise erro_json(404, "Nenhum paciente na fila.")
    return send_json(conn, 200, paciente.to_dict())


def rota_finalizar(conn, req: Request, paciente_id: int) -> None:
    exigir_autenticacao(req)
    data = ler_json(req)
    prognostico = texto_obrigatorio(data, "prognostico")
    resultado, paciente = hospital.finalizar(paciente_id, prognostico)
    if resultado == "nao_encontrado":
        raise erro_json(404, "Paciente não encontrado.")
    if resultado == "em_fila":
        raise erro_json(
            409,
            "Paciente está EM_FILA. Não é possível finalizar sem antes chamar para atendimento.",
        )
    if resultado == "atendido":
        raise erro_json(409, "Paciente já está ATENDIDO. Não há transição possível.")
    return send_json(conn, 200, paciente.to_dict())


def rota_estatisticas(conn) -> int:
    return send_json(conn, 200, hospital.estatisticas())


def metodo_nao_permitido(permitidos: list[str]) -> None:
    raise erro_json(
        405,
        "Método não permitido para esta rota.",
        {"Allow": ", ".join(permitidos)},
    )


def dispatch(conn, req: Request) -> int:
    path = req.path
    method = req.method

    if path == "/login":
        if method != "POST":
            metodo_nao_permitido(["POST"])
        return rota_login(conn, req)

    if path == "/pacientes":
        if method != "POST":
            metodo_nao_permitido(["POST"])
        return rota_cadastrar(conn, req)

    if path == "/fila":
        if method != "GET":
            metodo_nao_permitido(["GET"])
        return rota_fila(conn)

    if path == "/chamar":
        if method != "POST":
            metodo_nao_permitido(["POST"])
        return rota_chamar(conn, req)

    if path == "/estatisticas":
        if method != "GET":
            metodo_nao_permitido(["GET"])
        return rota_estatisticas(conn)

    finalizar = re.fullmatch(r"/pacientes/(\d+)/finalizar", path)
    if finalizar:
        if method != "POST":
            metodo_nao_permitido(["POST"])
        return rota_finalizar(conn, req, int(finalizar.group(1)))

    consulta = re.fullmatch(r"/pacientes/(\d+)", path)
    if consulta:
        if method != "GET":
            metodo_nao_permitido(["GET"])
        return rota_consultar(conn, int(consulta.group(1)))

    raise erro_json(404, "Rota não encontrada.")


def atender_cliente(conn: socket.socket, addr) -> None:
    status = "-"
    method = "-"
    path = "-"
    try:
        conn.settimeout(30)
        req = read_request(conn)
        if req is None:
            return
        method = req.method
        path = req.path
        status = str(dispatch(conn, req))
    except HttpError as exc:
        status = str(exc.status)
        try:
            send_json(conn, exc.status, {"erro": exc.message}, exc.headers or None)
        except OSError:
            pass
    except Exception:
        status = "500"
        traceback.print_exc()
        try:
            send_json(conn, 500, {"erro": "Erro interno do servidor."})
        except OSError:
            pass
    finally:
        print(f"[{addr[0]}:{addr[1]}] {method} {path} -> {status}", flush=True)
        try:
            conn.shutdown(socket.SHUT_RDWR)
        except OSError:
            pass
        conn.close()


def render_fila(pacientes) -> str:
    linhas = []
    for posicao, paciente in enumerate(pacientes, start=1):
        linhas.append(
            "<tr>"
            f"<td>{posicao}</td>"
            f"<td>{paciente.id}</td>"
            f"<td>{esc(paciente.nome)}</td>"
            f"<td>{esc(paciente.sintoma)}</td>"
            f"<td><span class=\"badge {paciente.prioridade}\">{esc(paciente.prioridade)}</span></td>"
            f"<td>{esc(paciente.horaChegada)}</td>"
            "</tr>"
        )
    corpo = (
        "\n".join(linhas)
        if linhas
        else '<tr><td colspan="6">Nenhum paciente aguardando atendimento.</td></tr>'
    )
    return f"""<!DOCTYPE html>
<html lang="pt-BR">
<head>
  <meta charset="utf-8">
  <title>MicroSUS — Fila</title>
  <style>
    body {{ font-family: Georgia, serif; margin: 2rem auto; max-width: 960px; color: #1c1917; background: #faf7f2; }}
    h1 {{ margin-bottom: 0.2rem; }}
    p {{ color: #57534e; }}
    table {{ width: 100%; border-collapse: collapse; background: white; }}
    th, td {{ text-align: left; padding: 0.7rem 0.8rem; border-bottom: 1px solid #e7e5e4; }}
    th {{ background: #292524; color: #fafaf9; font-weight: 600; }}
    .badge {{ padding: 0.15rem 0.55rem; border-radius: 999px; color: white; font-family: sans-serif; font-size: 0.85rem; }}
    .vermelho {{ background: #b91c1c; }}
    .amarelo {{ background: #a16207; }}
    .verde {{ background: #15803d; }}
  </style>
</head>
<body>
  <h1>Fila do pronto-socorro</h1>
  <p>Somente pacientes em EM_FILA. Ordem: vermelho, amarelo, verde. Na mesma cor, quem chegou primeiro.</p>
  <table>
    <thead>
      <tr>
        <th>#</th><th>ID</th><th>Nome</th><th>Sintoma</th><th>Prioridade</th><th>Chegada</th>
      </tr>
    </thead>
    <tbody>
      {corpo}
    </tbody>
  </table>
</body>
</html>
"""


def esc(texto: str) -> str:
    return (
        texto.replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
        .replace('"', "&quot;")
    )


def porta_e_auth(argv: list[str]) -> int:
    global auth_obrigatoria
    porta = 8080
    for arg in argv[1:]:
        if arg == "--sem-auth":
            auth_obrigatoria = False
        elif arg.isdigit():
            porta = int(arg)
        else:
            print(f"Argumento ignorado: {arg}", file=sys.stderr)
    if not 1 <= porta <= 65535:
        raise SystemExit("Porta inválida.")
    return porta


def main() -> None:
    porta = porta_e_auth(sys.argv)
    servidor = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    servidor.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    servidor.bind((HOST, porta))
    servidor.listen(50)
    modo = "ligada (admin / admin123)" if auth_obrigatoria else "desligada (--sem-auth)"
    print(f"MicroSUS em http://localhost:{porta}", flush=True)
    print(f"Autenticação: {modo}", flush=True)
    print("Uma thread por cliente. Ctrl+C encerra.", flush=True)
    try:
        while True:
            conn, addr = servidor.accept()
            threading.Thread(target=atender_cliente, args=(conn, addr), daemon=True).start()
    except KeyboardInterrupt:
        print("\nServidor encerrado.")
    finally:
        servidor.close()


if __name__ == "__main__":
    main()
