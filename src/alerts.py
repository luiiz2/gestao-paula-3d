"""Verificação de estoque mínimo e disparo de alertas via webhook/API do WhatsApp."""

from __future__ import annotations

import os
from datetime import datetime
from pathlib import Path

import requests
from dotenv import load_dotenv

from src.database import listar_insumos_criticos


def _ler_segredo_streamlit(chave: str) -> str:
    """Tenta ler configuração em st.secrets (Streamlit Community Cloud) sem quebrar fora da UI."""
    try:
        import streamlit as st

        valor = st.secrets.get(chave, "")
        return str(valor).strip() if valor is not None else ""
    except Exception:
        return ""


def _obter_config_whatsapp() -> dict[str, str]:
    """Carrega variáveis do .env / ambiente (ou st.secrets) sem nenhum valor sensível hardcoded."""
    load_dotenv(override=False)

    def _get(chave: str) -> str:
        return os.getenv(chave, "").strip() or _ler_segredo_streamlit(chave)

    return {
        "webhook_url": _get("WHATSAPP_WEBHOOK_URL"),
        "api_token": _get("WHATSAPP_API_TOKEN"),
        "recipient": _get("WHATSAPP_RECIPIENT"),
    }


def montar_mensagem_alerta(insumos_criticos: list[dict]) -> str:
    """Formata mensagem amigável para WhatsApp com todos os insumos abaixo/no mínimo."""
    linhas = [
        "⚠️ *ALERTA DE ESTOQUE — Gestão Paula 3D*",
        f"Data/hora: {datetime.now().strftime('%d/%m/%Y %H:%M')}",
        "",
        "Os seguintes insumos atingiram o nível crítico:",
    ]
    for item in insumos_criticos:
        qtd = float(item["quantidade_atual"])
        minimo = float(item["estoque_minimo"])
        un = item["unidade"]
        linhas.append(f"• {item['nome']}: {qtd:.1f} {un} (mínimo: {minimo:.1f} {un})")
    linhas.append("")
    linhas.append("Providenciar reposição para evitar paradas na fila de impressão.")
    return "\n".join(linhas)


def disparar_alertas_whatsapp(
    db_path: Path | None = None,
    *,
    timeout: int = 10,
) -> dict:
    """Verifica itens críticos e dispara webhook WhatsApp (ou modo simulação com log)."""
    criticos = listar_insumos_criticos(db_path)
    timestamp = datetime.now().isoformat(timespec="seconds")

    if not criticos:
        return {
            "status": "sem_pendencias",
            "timestamp": timestamp,
            "quantidade_itens": 0,
            "mensagem": "",
            "log": "Todos os insumos estão acima do estoque mínimo. Nenhum alerta disparado.",
            "payload": None,
        }

    config = _obter_config_whatsapp()
    mensagem = montar_mensagem_alerta(criticos)
    payload = {
        "recipient": config["recipient"] or "(não configurado)",
        "message": mensagem,
        "timestamp": timestamp,
        "itens_criticos": [
            {
                "id": item["id"],
                "nome": item["nome"],
                "categoria": item["categoria"],
                "unidade": item["unidade"],
                "quantidade_atual": float(item["quantidade_atual"]),
                "estoque_minimo": float(item["estoque_minimo"]),
            }
            for item in criticos
        ],
    }

    # Modo simulação seguro quando a URL do webhook não está configurada
    if not config["webhook_url"]:
        return {
            "status": "simulado",
            "timestamp": timestamp,
            "quantidade_itens": len(criticos),
            "mensagem": mensagem,
            "log": (
                "[MODO SIMULAÇÃO] WHATSAPP_WEBHOOK_URL não configurada no .env/Secrets. "
                f"Alerta gerado para {len(criticos)} insumo(s) crítico(s) sem envio externo."
            ),
            "payload": payload,
        }

    headers = {"Content-Type": "application/json"}
    if config["api_token"]:
        headers["Authorization"] = f"Bearer {config['api_token']}"

    try:
        resposta = requests.post(
            config["webhook_url"],
            json=payload,
            headers=headers,
            timeout=timeout,
        )
        resposta.raise_for_status()
        return {
            "status": "enviado",
            "timestamp": timestamp,
            "quantidade_itens": len(criticos),
            "http_status": resposta.status_code,
            "mensagem": mensagem,
            "log": (
                f"Alerta enviado com sucesso via webhook (HTTP {resposta.status_code}) "
                f"para {len(criticos)} insumo(s) crítico(s)."
            ),
            "payload": payload,
        }
    except requests.RequestException as exc:
        return {
            "status": "erro",
            "timestamp": timestamp,
            "quantidade_itens": len(criticos),
            "mensagem": mensagem,
            "log": f"Falha ao enviar alerta via webhook WhatsApp: {exc}",
            "payload": payload,
        }
