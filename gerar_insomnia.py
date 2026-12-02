"""Gera a coleção do Insomnia. Rode uma vez: python3 gerar_insomnia.py"""

import json
import time

NOW = int(time.time() * 1000)
BASE = "{{ _.base_url }}"
resources = []


def add(obj):
    obj.setdefault("created", NOW)
    obj.setdefault("modified", NOW)
    resources.append(obj)


def folder(fid, name, sort):
    add(
        {
            "_id": fid,
            "_type": "request_group",
            "parentId": "wrk_microsus",
            "name": name,
            "description": "",
            "environment": {},
            "environmentPropertyOrder": None,
            "metaSortKey": sort,
        }
    )


def request(rid, parent, name, method, path, description, body=None, auth=False, sort=0, extra_headers=None):
    headers = []
    if body is not None:
        headers.append({"name": "Content-Type", "value": "application/json", "id": f"{rid}_ct"})
    if auth:
        headers.append({"name": "Authorization", "value": "{{ _.chave }}", "id": f"{rid}_auth"})
    for index, (key, value) in enumerate(extra_headers or []):
        headers.append({"name": key, "value": value, "id": f"{rid}_x{index}"})
    item = {
        "_id": rid,
        "_type": "request",
        "parentId": parent,
        "name": name,
        "description": description,
        "method": method,
        "url": f"{BASE}{path}",
        "body": {},
        "parameters": [],
        "headers": headers,
        "authentication": {},
        "metaSortKey": sort,
        "isPrivate": False,
        "settingStoreCookies": True,
        "settingSendCookies": True,
        "settingDisableRenderRequestBody": False,
        "settingEncodeUrl": True,
        "settingRebuildPath": True,
        "settingFollowRedirects": "global",
    }
    if body is not None:
        item["body"] = {"mimeType": "application/json", "text": body}
    add(item)


add(
    {
        "_id": "wrk_microsus",
        "_type": "workspace",
        "parentId": None,
        "name": "MicroSUS",
        "description": "Servidor HTTP de fila de pronto-socorro. Rode com o servidor recém-iniciado para os ids baterem.",
        "scope": "collection",
    }
)
add(
    {
        "_id": "env_microsus",
        "_type": "environment",
        "parentId": "wrk_microsus",
        "name": "Base Environment",
        "data": {"base_url": "http://localhost:8080", "chave": ""},
        "dataPropertyOrder": {"&": ["base_url", "chave"]},
        "color": None,
        "isPrivate": False,
        "metaSortKey": 1,
    }
)

folder("fld_01", "01 Login", 100)
folder("fld_02", "02 Cadastro", 200)
folder("fld_03", "03 Fila e consultas", 300)
folder("fld_04", "04 Chamar e finalizar", 400)
folder("fld_05", "05 Rotas inválidas", 500)

n = 0


def step(parent, name, method, path, description, body=None, auth=False, extra_headers=None):
    global n
    n += 1
    request(
        f"req_{n:02d}",
        parent,
        f"{n:02d} {name}",
        method,
        path,
        description,
        body,
        auth,
        n,
        extra_headers,
    )


step(
    "fld_01",
    "Login senha errada → 403",
    "POST",
    "/login",
    "Esperado: 403 e {\"erro\": \"Credenciais inválidas.\"}",
    '{\n  "usuario": "admin",\n  "senha": "errada"\n}',
)
step(
    "fld_01",
    "Login sem senha → 400",
    "POST",
    "/login",
    "Esperado: 400. Campo obrigatório ausente: senha.",
    '{\n  "usuario": "admin"\n}',
)
step(
    "fld_01",
    "Login JSON inválido → 400",
    "POST",
    "/login",
    "Esperado: 400. JSON inválido.",
    "{",
)
step(
    "fld_01",
    "Login válido → 200",
    "POST",
    "/login",
    "Esperado: 200 {\"chave\": \"<12 hex>\"}. Copie a chave para o ambiente, no campo chave. Os POST seguintes usam Authorization: {{ _.chave }}.",
    '{\n  "usuario": "admin",\n  "senha": "admin123"\n}',
)
step(
    "fld_01",
    "GET /login → 405",
    "GET",
    "/login",
    "Esperado: 405. Header Allow: POST.",
)

step(
    "fld_02",
    "Cadastrar sem Authorization → 401",
    "POST",
    "/pacientes",
    "Esperado: 401. Não cria paciente.",
    '{\n  "nome": "Sem Token",\n  "sintoma": "dor",\n  "prioridade": "verde"\n}',
)
step(
    "fld_02",
    "Cadastrar com chave errada → 401",
    "POST",
    "/pacientes",
    "Esperado: 401.",
    '{\n  "nome": "Token Ruim",\n  "sintoma": "dor",\n  "prioridade": "verde"\n}',
    extra_headers=[("Authorization", "chave-errada")],
)
step(
    "fld_02",
    "Maria vermelho → 201 id 1",
    "POST",
    "/pacientes",
    "Esperado: 201. estado EM_FILA, prognostico null, id 1. Este é o primeiro da fila.",
    '{\n  "nome": "Maria Silva",\n  "sintoma": "dor no peito",\n  "prioridade": "vermelho"\n}',
    auth=True,
)
step(
    "fld_02",
    "João verde → 201 id 2",
    "POST",
    "/pacientes",
    "Esperado: 201 id 2. Verde chegou antes do amarelo, mas sai depois dele.",
    '{\n  "nome": "João Souza",\n  "sintoma": "tosse",\n  "prioridade": "verde"\n}',
    auth=True,
)
step(
    "fld_02",
    "Ana amarelo → 201 id 3",
    "POST",
    "/pacientes",
    "Esperado: 201 id 3.",
    '{\n  "nome": "Ana Lima",\n  "sintoma": "febre alta",\n  "prioridade": "amarelo"\n}',
    auth=True,
)
step(
    "fld_02",
    "Pedro verde → 201 id 4",
    "POST",
    "/pacientes",
    "Esperado: 201 id 4. Mesma cor do João: João (id 2) sai antes de Pedro.",
    '{\n  "nome": "Pedro Alves",\n  "sintoma": "corte no braço",\n  "prioridade": "verde"\n}',
    auth=True,
)
step(
    "fld_02",
    "Lúcia vermelho → 201 id 5",
    "POST",
    "/pacientes",
    "Esperado: 201 id 5. Vermelho, mas Maria (id 1) chegou antes e sai primeiro.",
    '{\n  "nome": "Lúcia Ferreira",\n  "sintoma": "falta de ar",\n  "prioridade": "vermelho"\n}',
    auth=True,
)
step(
    "fld_02",
    "Sem nome → 400",
    "POST",
    "/pacientes",
    "Esperado: 400. Não incrementa o id.",
    '{\n  "sintoma": "dor",\n  "prioridade": "verde"\n}',
    auth=True,
)
step(
    "fld_02",
    "Sem sintoma → 400",
    "POST",
    "/pacientes",
    "Esperado: 400.",
    '{\n  "nome": "Carlos",\n  "prioridade": "verde"\n}',
    auth=True,
)
step(
    "fld_02",
    "Sem prioridade → 400",
    "POST",
    "/pacientes",
    "Esperado: 400.",
    '{\n  "nome": "Carlos",\n  "sintoma": "dor"\n}',
    auth=True,
)
step(
    "fld_02",
    "Prioridade azul → 400",
    "POST",
    "/pacientes",
    "Esperado: 400. Use vermelho, amarelo ou verde.",
    '{\n  "nome": "Carlos",\n  "sintoma": "dor",\n  "prioridade": "azul"\n}',
    auth=True,
)
step(
    "fld_02",
    "Nome numérico → 400",
    "POST",
    "/pacientes",
    "Esperado: 400. Tipo incompatível.",
    '{\n  "nome": 10,\n  "sintoma": "dor",\n  "prioridade": "verde"\n}',
    auth=True,
)
step(
    "fld_02",
    "Nome vazio → 400",
    "POST",
    "/pacientes",
    "Esperado: 400.",
    '{\n  "nome": "   ",\n  "sintoma": "dor",\n  "prioridade": "verde"\n}',
    auth=True,
)
step(
    "fld_02",
    "JSON inválido → 400",
    "POST",
    "/pacientes",
    "Esperado: 400.",
    "{",
    auth=True,
)
step(
    "fld_02",
    "JSON que não é objeto → 400",
    "POST",
    "/pacientes",
    "Esperado: 400. O corpo deve ser um objeto JSON.",
    "[1, 2, 3]",
    auth=True,
)
step(
    "fld_02",
    "Corpo vazio → 400",
    "POST",
    "/pacientes",
    "Esperado: 400. Corpo ausente.",
    "",
    auth=True,
)

step(
    "fld_03",
    "GET /fila → 200 HTML",
    "GET",
    "/fila",
    "Esperado: 200 text/html. Ordem das linhas: Maria (vermelho), Lúcia (vermelho), Ana (amarelo), João (verde), Pedro (verde).",
)
step(
    "fld_03",
    "GET /pacientes/1 → 200",
    "GET",
    "/pacientes/1",
    "Esperado: 200. Maria, EM_FILA, prognostico null, horaChegada preenchida.",
)
step(
    "fld_03",
    "GET /pacientes/999 → 404",
    "GET",
    "/pacientes/999",
    "Esperado: 404. Paciente não encontrado.",
)
step(
    "fld_03",
    "GET /pacientes/abc → 404",
    "GET",
    "/pacientes/abc",
    "Esperado: 404. Rota não encontrada (id não numérico).",
)
step(
    "fld_03",
    "GET /estatisticas → 200",
    "GET",
    "/estatisticas",
    "Esperado: total 5; porEstado EM_FILA 5, EM_ATENDIMENTO 0, ATENDIDO 0; porPrioridade vermelho 2, amarelo 1, verde 2.",
)

step(
    "fld_04",
    "Finalizar Ana ainda EM_FILA → 409",
    "POST",
    "/pacientes/3/finalizar",
    "Esperado: 409. Paciente está EM_FILA. Não é possível finalizar sem antes chamar para atendimento.",
    '{\n  "prognostico": "alta"\n}',
    auth=True,
)
step(
    "fld_04",
    "Chamar → Maria id 1",
    "POST",
    "/chamar",
    "Esperado: 200. id 1, estado EM_ATENDIMENTO. Vermelho mais antigo.",
    None,
    auth=True,
)
step(
    "fld_04",
    "Finalizar Maria → 200 ATENDIDO",
    "POST",
    "/pacientes/1/finalizar",
    "Esperado: 200. estado ATENDIDO, prognostico preenchido.",
    '{\n  "prognostico": "infarto estabilizado, encaminhada à UTI"\n}',
    auth=True,
)
step(
    "fld_04",
    "Finalizar Maria de novo → 409",
    "POST",
    "/pacientes/1/finalizar",
    "Esperado: 409. Paciente já está ATENDIDO. Não há transição possível.",
    '{\n  "prognostico": "tentativa inválida"\n}',
    auth=True,
)
step(
    "fld_04",
    "GET /pacientes/1 já atendida",
    "GET",
    "/pacientes/1",
    "Esperado: 200. estado ATENDIDO e prognostico não nulo.",
)
step(
    "fld_04",
    "Chamar → Lúcia id 5",
    "POST",
    "/chamar",
    "Esperado: 200. id 5 Lúcia, EM_ATENDIMENTO. Segundo vermelho.",
    None,
    auth=True,
)
step(
    "fld_04",
    "GET /fila sem os vermelhos",
    "GET",
    "/fila",
    "Esperado: 200 HTML só com Ana, João e Pedro, nessa ordem.",
)
step(
    "fld_04",
    "Finalizar id 999 → 404",
    "POST",
    "/pacientes/999/finalizar",
    "Esperado: 404.",
    '{\n  "prognostico": "alta"\n}',
    auth=True,
)
step(
    "fld_04",
    "Finalizar Lúcia sem prognostico → 400",
    "POST",
    "/pacientes/5/finalizar",
    "Esperado: 400. Lúcia continua EM_ATENDIMENTO.",
    "{}",
    auth=True,
)
step(
    "fld_04",
    "Prognóstico numérico → 400",
    "POST",
    "/pacientes/5/finalizar",
    "Esperado: 400. Campo prognostico deve ser texto.",
    '{\n  "prognostico": 10\n}',
    auth=True,
)
step(
    "fld_04",
    "Finalizar Lúcia → 200",
    "POST",
    "/pacientes/5/finalizar",
    "Esperado: 200. estado ATENDIDO.",
    '{\n  "prognostico": "crise asmática controlada"\n}',
    auth=True,
)
step(
    "fld_04",
    "Chamar → Ana id 3",
    "POST",
    "/chamar",
    "Esperado: 200. id 3 Ana. Amarelo antes dos verdes.",
    None,
    auth=True,
)
step(
    "fld_04",
    "Chamar → João id 2",
    "POST",
    "/chamar",
    "Esperado: 200. id 2 João. Verde mais antigo.",
    None,
    auth=True,
)
step(
    "fld_04",
    "Chamar → Pedro id 4",
    "POST",
    "/chamar",
    "Esperado: 200. id 4 Pedro.",
    None,
    auth=True,
)
step(
    "fld_04",
    "Chamar com fila vazia → 404",
    "POST",
    "/chamar",
    "Esperado: 404. Nenhum paciente na fila.",
    None,
    auth=True,
)
step(
    "fld_04",
    "Chamar sem Authorization → 401",
    "POST",
    "/chamar",
    "Esperado: 401.",
)
step(
    "fld_04",
    "GET /fila vazia",
    "GET",
    "/fila",
    "Esperado: 200 HTML com a mensagem de nenhum paciente aguardando.",
)
step(
    "fld_04",
    "GET /estatisticas finais",
    "GET",
    "/estatisticas",
    "Esperado: total 5; EM_FILA 0; EM_ATENDIMENTO 3 (Ana, João, Pedro); ATENDIDO 2 (Maria, Lúcia); vermelho 2, amarelo 1, verde 2.",
)

step("fld_05", "GET /pacientes → 405", "GET", "/pacientes", "Esperado: 405. Allow: POST.")
step("fld_05", "GET /chamar → 405", "GET", "/chamar", "Esperado: 405. Allow: POST.")
step(
    "fld_05",
    "POST /fila → 405",
    "POST",
    "/fila",
    "Esperado: 405. Allow: GET.",
    "{}",
    auth=True,
)
step(
    "fld_05",
    "POST /estatisticas → 405",
    "POST",
    "/estatisticas",
    "Esperado: 405. Allow: GET.",
    "{}",
    auth=True,
)
step("fld_05", "DELETE /pacientes/1 → 405", "DELETE", "/pacientes/1", "Esperado: 405. Allow: GET.")
step("fld_05", "PUT /pacientes/1 → 405", "PUT", "/pacientes/1", "Esperado: 405. Allow: GET.")
step(
    "fld_05",
    "GET /pacientes/1/finalizar → 405",
    "GET",
    "/pacientes/1/finalizar",
    "Esperado: 405. Allow: POST.",
)
step("fld_05", "GET / → 404", "GET", "/", "Esperado: 404. Rota não encontrada.")
step("fld_05", "GET /naoexiste → 404", "GET", "/naoexiste", "Esperado: 404.")
step(
    "fld_05",
    "POST /naoexiste → 404",
    "POST",
    "/naoexiste",
    "Esperado: 404.",
    "{}",
    auth=True,
)

export = {
    "_type": "export",
    "__export_format": 4,
    "__export_date": time.strftime("%Y-%m-%dT%H:%M:%S.000Z", time.gmtime()),
    "__export_source": "microsus",
    "resources": resources,
}

with open("microsus-insomnia.json", "w", encoding="utf-8") as fh:
    json.dump(export, fh, ensure_ascii=False, indent=2)
    fh.write("\n")

print(f"{n} requisições")
