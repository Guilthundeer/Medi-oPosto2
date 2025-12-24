# -*- coding: utf-8 -*-
# =============================================================================
# DOMAIN LAYER - Regras de Negocio Puras
# =============================================================================

from dataclasses import dataclass
from typing import Optional
from enum import Enum


class StatusMedicao(Enum):
    OK = "OK"
    ALERTA = "ALERTA"
    ALERTA_NEGATIVO = "ALERTA (NEGATIVO)"
    ALERTA_CAPACIDADE = "ALERTA (CAPACIDADE)"
    ERRO = "ERRO"


@dataclass
class Tanque:
    """Entidade de Dominio: Tanque de Combustivel"""
    combustivel: str
    capacidade_litros: float
    linha_planilha: int

    def __post_init__(self):
        if self.capacidade_litros <= 0:
            raise ValueError("Capacidade deve ser positiva")


@dataclass
class Posto:
    """Entidade de Dominio: Posto de Combustivel"""
    nome: str
    tanques: dict
    colunas_planilha: dict

    def obter_tanque(self, combustivel: str) -> Tanque:
        chave = combustivel.replace(" ", "").upper()
        if chave not in self.tanques:
            raise ValueError(f"Combustivel '{combustivel}' nao configurado para {self.nome}")
        return self.tanques[chave]


@dataclass
class Medicao:
    """Entidade de Dominio: Medicao de Tanque"""
    posto: str
    combustivel: str
    valor_atual: float
    valor_referencia: float
    valor_descarga: float
    capacidade_tanque: float

    def calcular_base_esperada(self) -> float:
        """Calcula valor esperado: referencia + descarga"""
        return self.valor_referencia + self.valor_descarga

    def calcular_variacao(self) -> float:
        """Calcula diferenca entre atual e base esperada"""
        return abs(self.valor_atual - self.calcular_base_esperada())

    def calcular_tolerancia(self) -> float:
        """Calcula tolerancia de 25% da capacidade"""
        return self.capacidade_tanque * 0.25


class RegraValidacaoMedicao:
    """Regra de Negocio: Validacao de Medicoes"""

    @staticmethod
    def validar(medicao: Medicao) -> StatusMedicao:
        """
        Aplica regras de validacao:
        1. Verifica valor negativo
        2. Verifica transbordo (> capacidade)
        3. Verifica variacao dentro da tolerancia (25%)
        """
        # Regra 1: Valor Negativo
        if medicao.valor_atual < 0:
            return StatusMedicao.ALERTA_NEGATIVO

        # Regra 2: Transbordo
        if medicao.valor_atual > medicao.capacidade_tanque:
            return StatusMedicao.ALERTA_CAPACIDADE

        # Regra 3: Tolerancia de Variacao
        variacao = medicao.calcular_variacao()
        tolerancia = medicao.calcular_tolerancia()

        if variacao <= tolerancia:
            return StatusMedicao.OK
        else:
            return StatusMedicao.ALERTA


# =============================================================================
# INTERFACES LAYER - Portas (Abstracoes)
# =============================================================================

from abc import ABC, abstractmethod


class IRepositorioMedicoes(ABC):
    """Porta: Interface para leitura/escrita de medicoes"""

    @abstractmethod
    def ler_valor(self, posto: str, combustivel: str, tipo_coluna: str) -> float:
        pass

    @abstractmethod
    def escrever_valor(self, posto: str, combustivel: str, tipo_coluna: str, valor: float) -> bool:
        pass

    @abstractmethod
    def escrever_status(self, posto: str, combustivel: str, status: StatusMedicao) -> bool:
        pass


class IConfiguracoesPostos(ABC):
    """Porta: Interface para configuracoes dos postos"""

    @abstractmethod
    def obter_posto(self, nome: str) -> Posto:
        pass


# =============================================================================
# APPLICATION LAYER - Casos de Uso
# =============================================================================

import logging

logger = logging.getLogger(__name__)


class ProcessarLancamentoMedicao:
    """Caso de Uso: Processar Lancamento de Medicao"""

    def __init__(
        self,
        repositorio: IRepositorioMedicoes,
        configuracoes: IConfiguracoesPostos
    ):
        self.repositorio = repositorio
        self.configuracoes = configuracoes

    def executar(
        self,
        posto: str,
        combustivel: str,
        valor_novo_medicao: float,
        turno: str = "tarde"
    ) -> StatusMedicao:
        """
        Fluxo completo do lancamento:
        1. Ajustar referencia conforme turno
        2. Ler descarga
        3. Escrever nova medicao
        4. Validar
        5. Escrever status
        """
        logger.info(f"--- Processando: {posto} [{combustivel}] Turno: {turno} ---")

        try:
            # Obter configuracao do posto
            config_posto = self.configuracoes.obter_posto(posto)
            tanque = config_posto.obter_tanque(combustivel)

            # PASSO 1: Ajuste de Referencia baseado no Turno
            if turno.lower() == "manha":
                # Manha: Atual vira Referencia
                valor_fechamento = self.repositorio.ler_valor(posto, combustivel, "atual")
                self.repositorio.escrever_valor(posto, combustivel, "referencia", valor_fechamento)
                valor_referencia = valor_fechamento
                logger.info(f"Turno manha: Ref atualizada para {valor_referencia}")
            else:
                # Tarde: Usa referencia ja definida
                valor_referencia = self.repositorio.ler_valor(posto, combustivel, "referencia")
                logger.info(f"Turno tarde: Ref mantida em {valor_referencia}")

            # PASSO 2: Ler Descarga
            valor_descarga = self.repositorio.ler_valor(posto, combustivel, "descarga")

            # PASSO 3: Escrever Nova Medicao
            self.repositorio.escrever_valor(posto, combustivel, "atual", valor_novo_medicao)

            # PASSO 4: Validar
            medicao = Medicao(
                posto=posto,
                combustivel=combustivel,
                valor_atual=valor_novo_medicao,
                valor_referencia=valor_referencia,
                valor_descarga=valor_descarga,
                capacidade_tanque=tanque.capacidade_litros
            )

            status = RegraValidacaoMedicao.validar(medicao)

            # Log detalhado em caso de alerta
            if status == StatusMedicao.ALERTA:
                logger.warning(
                    f"ALERTA VARIACAO {posto} {combustivel}: "
                    f"Esperado: {medicao.calcular_base_esperada():.0f} | "
                    f"Medido: {valor_novo_medicao:.0f} | "
                    f"Dif: {medicao.calcular_variacao():.0f} "
                    f"(Max: {medicao.calcular_tolerancia():.0f})"
                )

            # PASSO 5: Escrever Status
            self.repositorio.escrever_status(posto, combustivel, status)

            logger.info(f"Status Final: {status.value}")
            return status

        except Exception as e:
            logger.error(f"Falha ao processar {posto}: {e}")
            return StatusMedicao.ERRO


# =============================================================================
# INFRASTRUCTURE LAYER - Implementacoes Concretas
# =============================================================================

import requests
import time


class ConfiguracoesPostosEmMemoria(IConfiguracoesPostos):
    """Implementacao: Configuracoes hardcoded dos postos"""

    CAPACIDADES_MESTRE = {
        "ARAMINA": {
            "GC1": {"linha": 4, "cap": 45000}, "A1": {"linha": 5, "cap": 75000},
            "DS500": {"linha": 6, "cap": 45000}, "DS10": {"linha": 7, "cap": 45000},
            "colunas": {"descarga": "B", "referencia": "C", "atual": "D", "status": "H"}
        },
        "SERTAOZINHO": {
            "GC1": {"linha": 9, "cap": 30000}, "A1": {"linha": 10, "cap": 40000},
            "DS500": {"linha": 11, "cap": 20000}, "DS10": {"linha": 12, "cap": 30000},
            "colunas": {"descarga": "B", "referencia": "C", "atual": "D", "status": "H"}
        },
        "BIRA": {
            "GC1": {"linha": 14, "cap": 20000}, "A1": {"linha": 15, "cap": 60000},
            "DS500": {"linha": 16, "cap": 20000}, "DS10": {"linha": 17, "cap": 20000},
            "colunas": {"descarga": "B", "referencia": "C", "atual": "D", "status": "H"}
        },
        "PSE": {
            "GA1": {"linha": 19, "cap": 15000}, "A1": {"linha": 20, "cap": 45000},
            "DS500": {"linha": 21, "cap": 15000}, "DS10": {"linha": 22, "cap": 15000},
            "colunas": {"descarga": "B", "referencia": "C", "atual": "D", "status": "H"}
        },
        "MAJOR NICACIO": {
            "GA1": {"linha": 24, "cap": 20000}, "A1": {"linha": 25, "cap": 20000},
            "DS500": {"linha": 26, "cap": 10000}, "DS10": {"linha": 27, "cap": 10000},
            "colunas": {"descarga": "B", "referencia": "C", "atual": "D", "status": "H"}
        },
        "SALES DE OLIVEIRA": {
            "GC1": {"linha": 4, "cap": 15000}, "A1": {"linha": 5, "cap": 30000},
            "DS500": {"linha": 6, "cap": 30000}, "DS10": {"linha": 7, "cap": 15000},
            "colunas": {"descarga": "K", "referencia": "L", "atual": "M", "status": "R"}
        },
        "IGARAPAVA": {
            "GC1": {"linha": 9, "cap": 15000}, "A1": {"linha": 10, "cap": 15000},
            "DS500": {"linha": 11, "cap": 20000}, "DS10": {"linha": 12, "cap": 10000},
            "colunas": {"descarga": "K", "referencia": "L", "atual": "M", "status": "R"}
        },
        "ORLANDIA": {
            "GC1": {"linha": 14, "cap": 20000}, "A1": {"linha": 15, "cap": 30000},
            "DS500": {"linha": 16, "cap": 20000}, "DS10": {"linha": 17, "cap": 20000},
            "colunas": {"descarga": "K", "referencia": "L", "atual": "M", "status": "R"}
        },
        "CRUZ DAS POSSES": {
            "GC1": {"linha": 19, "cap": 40000}, "A1": {"linha": 20, "cap": 60000},
            "DS500": {"linha": 21, "cap": 60000}, "DS10": {"linha": 22, "cap": 20000},
            "colunas": {"descarga": "K", "referencia": "L", "atual": "M", "status": "R"}
        },
        "MOCOCA": {
            "GA1": {"linha": 24, "cap": 15000}, "A1": {"linha": 25, "cap": 15000},
            "DS500": {"linha": 26, "cap": 15000}, "DS10": {"linha": 27, "cap": 15000},
            "colunas": {"descarga": "K", "referencia": "L", "atual": "M", "status": "R"}
        },
        "MONTE ALTO": {
            "GC1": {"linha": 4, "cap": 15000}, "A1": {"linha": 5, "cap": 15000},
            "DS500": {"linha": 6, "cap": 15000}, "DS10": {"linha": 7, "cap": 15000},
            "colunas": {"descarga": "T", "referencia": "U", "atual": "V", "status": "AA"}
        },
        "BR-050": {
            "GC1": {"linha": 9, "cap": 15000}, "A1": {"linha": 10, "cap": 15000},
            "DS500": {"linha": 11, "cap": 30000}, "DS10": {"linha": 12, "cap": 30000},
            "colunas": {"descarga": "T", "referencia": "U", "atual": "V", "status": "AA"}
        },
        "CACHOEIRINHA": {
            "GC1": {"linha": 14, "cap": 20000}, "A1": {"linha": 15, "cap": 30000},
            "DS500": {"linha": 16, "cap": 20000}, "DS10": {"linha": 17, "cap": 20000},
            "colunas": {"descarga": "T", "referencia": "U", "atual": "V", "status": "AA"}
        },
        "CRISTAIS": {
            "GC1": {"linha": 19, "cap": 30000}, "A1": {"linha": 20, "cap": 40000},
            "DS500": {"linha": 21, "cap": 10000}, "DS10": {"linha": 22, "cap": 10000},
            "colunas": {"descarga": "T", "referencia": "U", "atual": "V", "status": "AA"}
        },
        "PORTO FERREIRA": {
            "GA1": {"linha": 24, "cap": 20000}, "A1": {"linha": 25, "cap": 20000},
            "DS500": {"linha": 26, "cap": 10000}, "DS10": {"linha": 27, "cap": 10000},
            "colunas": {"descarga": "T", "referencia": "U", "atual": "V", "status": "AA"}
        },
        "VOTUPORANGA": {
            "GC1": {"linha": 4, "cap": 15000}, "A1": {"linha": 5, "cap": 30000},
            "DS500": {"linha": 6, "cap": 30000}, "DS10": {"linha": 7, "cap": 15000},
            "colunas": {"descarga": "AC", "referencia": "AD", "atual": "AE", "status": "AJ"}
        },
        "BIRIGUI": {
            "GC1": {"linha": 9, "cap": 30000}, "A1": {"linha": 10, "cap": 60000},
            "DS500": {"linha": 11, "cap": 15000}, "DS10": {"linha": 12, "cap": 15000},
            "colunas": {"descarga": "AC", "referencia": "AD", "atual": "AE", "status": "AJ"}
        },
        "TUPACIGUARA": {
            "GC1": {"linha": 19, "cap": 30000}, "A1": {"linha": 20, "cap": 30000},
            "DS500": {"linha": 21, "cap": 30000}, "DS10": {"linha": 22, "cap": 30000},
            "colunas": {"descarga": "AC", "referencia": "AD", "atual": "AE", "status": "AJ"}
        }
    }

    def obter_posto(self, nome: str) -> Posto:
        nome_key = nome.upper()
        if nome_key not in self.CAPACIDADES_MESTRE:
            raise ValueError(f"Posto '{nome}' nao encontrado")

        config = self.CAPACIDADES_MESTRE[nome_key]
        tanques = {}

        for combustivel, dados in config.items():
            if combustivel == "colunas":
                continue
            tanques[combustivel] = Tanque(
                combustivel=combustivel,
                capacidade_litros=dados["cap"],
                linha_planilha=dados["linha"]
            )

        return Posto(
            nome=nome_key,
            tanques=tanques,
            colunas_planilha=config["colunas"]
        )


class ExcelWebRepositorio(IRepositorioMedicoes):
    """Implementacao: Microsoft Graph API"""

    def __init__(self, credenciais: dict, configuracoes: IConfiguracoesPostos):
        self.credenciais = credenciais
        self.configuracoes = configuracoes
        self.base_url = (
            f"https://graph.microsoft.com/v1.0/sites/{credenciais['SITE_ID']}"
            f"/drives/{credenciais['DRIVE_ID']}/items/{credenciais['ITEM_ID']}/workbook"
        )
        self.token = None
        self.token_expira = 0
        self.timeout = 15

    def _get_access_token(self):
        if self.token and time.time() < self.token_expira:
            return self.token

        url = f"https://login.microsoftonline.com/{self.credenciais['TENANT_ID']}/oauth2/v2.0/token"
        data = {
            "client_id": self.credenciais["CLIENT_ID"],
            "client_secret": self.credenciais["CLIENT_SECRET"],
            "scope": "https://graph.microsoft.com/.default",
            "grant_type": "client_credentials",
        }

        response = requests.post(url, data=data, timeout=self.timeout)
        response.raise_for_status()
        res_data = response.json()

        self.token = res_data["access_token"]
        self.token_expira = time.time() + res_data["expires_in"] - 60
        logger.info("Token de acesso renovado.")
        return self.token

    def _get_headers(self):
        return {
            "Authorization": f"Bearer {self._get_access_token()}",
            "Content-Type": "application/json",
            "Accept": "application/json"
        }

    def _get_endereco(self, posto: str, combustivel: str, tipo_coluna: str) -> str:
        config_posto = self.configuracoes.obter_posto(posto)
        tanque = config_posto.obter_tanque(combustivel)
        coluna = config_posto.colunas_planilha[tipo_coluna]
        return f"{coluna}{tanque.linha_planilha}"

    def ler_valor(self, posto: str, combustivel: str, tipo_coluna: str) -> float:
        try:
            endereco = self._get_endereco(posto, combustivel, tipo_coluna)
            url = f"{self.base_url}/worksheets('{self.credenciais['NOME_ABA']}')/range(address='{endereco}')"

            response = requests.get(url, headers=self._get_headers(), timeout=self.timeout)
            response.raise_for_status()

            val = response.json().get("values", [[None]])[0][0]

            if val is None or val == "":
                return 0.0

            return float(val)

        except (ValueError, TypeError):
            logger.warning(f"Valor invalido em {posto}-{combustivel} ({tipo_coluna}). Assumindo 0.0")
            return 0.0

    def escrever_valor(self, posto: str, combustivel: str, tipo_coluna: str, valor: float) -> bool:
        endereco = self._get_endereco(posto, combustivel, tipo_coluna)
        url = f"{self.base_url}/worksheets('{self.credenciais['NOME_ABA']}')/range(address='{endereco}')"

        payload = {"values": [[valor]]}

        response = requests.patch(url, headers=self._get_headers(), json=payload, timeout=self.timeout)
        response.raise_for_status()
        return True

    def escrever_status(self, posto: str, combustivel: str, status: StatusMedicao) -> bool:
        return self.escrever_valor(posto, combustivel, "status", status.value)


# =============================================================================
# TESTES AUTOMATIZADOS
# =============================================================================

import pytest


# --- TESTES DE DOMINIO ---

def test_tanque_capacidade_positiva():
    with pytest.raises(ValueError):
        Tanque(combustivel="GC1", capacidade_litros=0, linha_planilha=4)


def test_medicao_calcula_base_esperada_sem_descarga():
    medicao = Medicao(
        posto="ARAMINA",
        combustivel="GC1",
        valor_atual=25000,
        valor_referencia=20000,
        valor_descarga=0,
        capacidade_tanque=45000
    )
    assert medicao.calcular_base_esperada() == 20000


def test_medicao_calcula_base_esperada_com_descarga():
    medicao = Medicao(
        posto="ARAMINA",
        combustivel="GC1",
        valor_atual=35000,
        valor_referencia=20000,
        valor_descarga=15000,
        capacidade_tanque=45000
    )
    assert medicao.calcular_base_esperada() == 35000


def test_medicao_calcula_tolerancia():
    medicao = Medicao(
        posto="ARAMINA",
        combustivel="GC1",
        valor_atual=25000,
        valor_referencia=20000,
        valor_descarga=0,
        capacidade_tanque=40000
    )
    assert medicao.calcular_tolerancia() == 10000


def test_validacao_valor_negativo():
    medicao = Medicao(
        posto="ARAMINA",
        combustivel="GC1",
        valor_atual=-1000,
        valor_referencia=20000,
        valor_descarga=0,
        capacidade_tanque=45000
    )
    assert RegraValidacaoMedicao.validar(medicao) == StatusMedicao.ALERTA_NEGATIVO


def test_validacao_transbordo():
    medicao = Medicao(
        posto="ARAMINA",
        combustivel="GC1",
        valor_atual=50000,
        valor_referencia=20000,
        valor_descarga=0,
        capacidade_tanque=45000
    )
    assert RegraValidacaoMedicao.validar(medicao) == StatusMedicao.ALERTA_CAPACIDADE


def test_validacao_dentro_tolerancia():
    medicao = Medicao(
        posto="ARAMINA",
        combustivel="GC1",
        valor_atual=25000,
        valor_referencia=20000,
        valor_descarga=0,
        capacidade_tanque=45000
    )
    assert RegraValidacaoMedicao.validar(medicao) == StatusMedicao.OK


def test_validacao_fora_tolerancia():
    medicao = Medicao(
        posto="ARAMINA",
        combustivel="GC1",
        valor_atual=40000,
        valor_referencia=20000,
        valor_descarga=0,
        capacidade_tanque=45000
    )
    assert RegraValidacaoMedicao.validar(medicao) == StatusMedicao.ALERTA


def test_validacao_com_descarga_ok():
    medicao = Medicao(
        posto="ARAMINA",
        combustivel="GC1",
        valor_atual=35000,
        valor_referencia=20000,
        valor_descarga=15000,
        capacidade_tanque=45000
    )
    assert RegraValidacaoMedicao.validar(medicao) == StatusMedicao.OK


# --- MOCKS PARA TESTES DE CASO DE USO ---

class RepositorioMock(IRepositorioMedicoes):
    def __init__(self):
        self.dados = {}
        self.historico_escrita = []

    def ler_valor(self, posto: str, combustivel: str, tipo_coluna: str) -> float:
        chave = f"{posto}_{combustivel}_{tipo_coluna}"
        return self.dados.get(chave, 0.0)

    def escrever_valor(self, posto: str, combustivel: str, tipo_coluna: str, valor: float) -> bool:
        chave = f"{posto}_{combustivel}_{tipo_coluna}"
        self.dados[chave] = valor
        self.historico_escrita.append((posto, combustivel, tipo_coluna, valor))
        return True

    def escrever_status(self, posto: str, combustivel: str, status: StatusMedicao) -> bool:
        return self.escrever_valor(posto, combustivel, "status", status.value)


# --- TESTES DE CASO DE USO ---

def test_processar_lancamento_turno_manha():
    repo = RepositorioMock()
    config = ConfiguracoesPostosEmMemoria()

    repo.dados["ARAMINA_GC1_atual"] = 18000.0

    caso_uso = ProcessarLancamentoMedicao(repo, config)
    status = caso_uso.executar("ARAMINA", "GC1", 22000, turno="manha")

    assert repo.dados["ARAMINA_GC1_referencia"] == 18000.0
    assert status == StatusMedicao.OK


def test_processar_lancamento_turno_tarde():
    repo = RepositorioMock()
    config = ConfiguracoesPostosEmMemoria()

    repo.dados["ARAMINA_GC1_referencia"] = 20000.0
    repo.dados["ARAMINA_GC1_descarga"] = 0.0

    caso_uso = ProcessarLancamentoMedicao(repo, config)
    status = caso_uso.executar("ARAMINA", "GC1", 25000, turno="tarde")

    assert repo.dados["ARAMINA_GC1_referencia"] == 20000.0
    assert status == StatusMedicao.OK


def test_processar_lancamento_com_descarga():
    repo = RepositorioMock()
    config = ConfiguracoesPostosEmMemoria()

    repo.dados["ARAMINA_GC1_referencia"] = 10000.0
    repo.dados["ARAMINA_GC1_descarga"] = 30000.0

    caso_uso = ProcessarLancamentoMedicao(repo, config)
    status = caso_uso.executar("ARAMINA", "GC1", 40000, turno="tarde")

    assert status == StatusMedicao.OK


def test_processar_lancamento_alerta():
    repo = RepositorioMock()
    config = ConfiguracoesPostosEmMemoria()

    repo.dados["ARAMINA_GC1_referencia"] = 10000.0
    repo.dados["ARAMINA_GC1_descarga"] = 0.0

    caso_uso = ProcessarLancamentoMedicao(repo, config)
    status = caso_uso.executar("ARAMINA", "GC1", 35000, turno="tarde")

    assert status == StatusMedicao.ALERTA


# --- EXECUCAO DOS TESTES ---
if __name__ == "__main__":
    try:
        import pytest
        pytest.main([__file__, "-v"])
    except ModuleNotFoundError:
        print("pytest não instalado. Execução normal ignorando testes.")

