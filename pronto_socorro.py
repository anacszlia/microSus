"""Estado em memória do pronto-socorro: pacientes, fila e transições."""

from __future__ import annotations

import threading
from dataclasses import asdict, dataclass
from datetime import datetime

ESTADOS = ("EM_FILA", "EM_ATENDIMENTO", "ATENDIDO")
PRIORIDADES = ("vermelho", "amarelo", "verde")
# Menor número sai primeiro. Dentro da mesma prioridade, o id (ordem de chegada) desempata.
ORDEM_PRIORIDADE = {"vermelho": 0, "amarelo": 1, "verde": 2}


@dataclass
class Paciente:
    id: int
    nome: str
    sintoma: str
    prioridade: str
    estado: str
    horaChegada: str
    prognostico: str | None = None

    def to_dict(self) -> dict:
        return asdict(self)


class ProntoSocorro:
    def __init__(self):
        self._lock = threading.Lock()
        self._pacientes: dict[int, Paciente] = {}
        self._proximo_id = 1

    def cadastrar(self, nome: str, sintoma: str, prioridade: str) -> Paciente:
        with self._lock:
            paciente = Paciente(
                id=self._proximo_id,
                nome=nome,
                sintoma=sintoma,
                prioridade=prioridade,
                estado="EM_FILA",
                horaChegada=datetime.now().strftime("%Y-%m-%dT%H:%M:%S"),
                prognostico=None,
            )
            self._proximo_id += 1
            self._pacientes[paciente.id] = paciente
            return Paciente(**paciente.to_dict())

    def buscar(self, paciente_id: int) -> Paciente | None:
        with self._lock:
            paciente = self._pacientes.get(paciente_id)
            if paciente is None:
                return None
            return Paciente(**paciente.to_dict())

    def fila(self) -> list[Paciente]:
        """Só EM_FILA, vermelho antes de amarelo antes de verde, FIFO na mesma cor."""
        with self._lock:
            esperando = [p for p in self._pacientes.values() if p.estado == "EM_FILA"]
            esperando.sort(key=lambda p: (ORDEM_PRIORIDADE[p.prioridade], p.id))
            return [Paciente(**p.to_dict()) for p in esperando]

    def chamar(self) -> Paciente | None:
        """Próximo da fila passa de EM_FILA para EM_ATENDIMENTO.

        Paciente EM_ATENDIMENTO ou ATENDIDO nunca é escolhido: a seleção olha
        apenas quem ainda está EM_FILA. Por isso não existe transição de
        'chamar de novo' quem já saiu da fila.
        """
        with self._lock:
            esperando = [p for p in self._pacientes.values() if p.estado == "EM_FILA"]
            if not esperando:
                return None
            esperando.sort(key=lambda p: (ORDEM_PRIORIDADE[p.prioridade], p.id))
            escolhido = esperando[0]
            escolhido.estado = "EM_ATENDIMENTO"
            return Paciente(**escolhido.to_dict())

    def finalizar(self, paciente_id: int, prognostico: str) -> tuple[str, Paciente | None]:
        """Retorna (resultado, paciente).

        resultado: 'ok' | 'nao_encontrado' | 'em_fila' | 'atendido'
        """
        with self._lock:
            paciente = self._pacientes.get(paciente_id)
            if paciente is None:
                return "nao_encontrado", None
            if paciente.estado == "EM_FILA":
                return "em_fila", Paciente(**paciente.to_dict())
            if paciente.estado == "ATENDIDO":
                return "atendido", Paciente(**paciente.to_dict())
            paciente.estado = "ATENDIDO"
            paciente.prognostico = prognostico
            return "ok", Paciente(**paciente.to_dict())

    def estatisticas(self) -> dict:
        with self._lock:
            por_estado = {estado: 0 for estado in ESTADOS}
            por_prioridade = {prioridade: 0 for prioridade in PRIORIDADES}
            for paciente in self._pacientes.values():
                por_estado[paciente.estado] += 1
                por_prioridade[paciente.prioridade] += 1
            return {
                "total": len(self._pacientes),
                "porEstado": por_estado,
                "porPrioridade": por_prioridade,
            }
