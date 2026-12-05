"""Referências iniciais de segmento (ticket potencial, CNAE e palavras-chave).

Seed de partida: revisar pela área comercial antes de usar em decisões. Idempotente: só insere se a tabela
``segment_references`` estiver vazia. Não faz commit (quem chama decide). Uso manual:
``cd backend && .venv/bin/python -m app.seeds.segment_references``.
"""
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import SegmentReference

SOURCE = "seed inicial — revisar"


def _ref(segment: str, potential: str, cnae: list[str], keywords: list[str], subsegment: str | None = None,
         model: str | None = "B2B") -> dict:
    return {"segment": segment, "subsegment": subsegment, "business_model": model, "cnae_prefixes": cnae,
            "keywords": keywords, "ticket_potential": potential, "source": SOURCE, "active": True}


SEED: list[dict] = [
    _ref("Indústria", "alto", [f"{d:02d}" for d in range(10, 34)],
         ["indústria", "industria", "fabricante", "manufatura", "produção industrial"]),
    _ref("Construção e incorporação", "muito_alto", ["41", "42", "43"],
         ["incorporadora", "construtora", "incorporação", "construção civil"]),
    _ref("Engenharia", "alto", ["7112"], ["engenharia", "projetos de engenharia"]),
    _ref("Software e SaaS", "alto", ["62", "6311"], ["software", "saas", "desenvolvimento de software"]),
    _ref("Clínicas médicas", "medio", ["8630"], ["clínica", "clinica", "consultório médico", "consultorio medico"],
         model="B2C"),
    _ref("Odontologia", "medio", ["8630504"], ["odontologia", "dentista", "ortodontia", "implante dentário"],
         subsegment="Odontologia", model="B2C"),
    _ref("Estética e beleza", "baixo", ["9602"], ["estética", "estetica", "salão de beleza", "barbearia"], model="B2C"),
    _ref("Advocacia", "alto", ["6911"], ["advocacia", "advogados", "escritório de advocacia"]),
    _ref("Contabilidade", "medio", ["6920"], ["contabilidade", "contador", "escritório contábil"]),
    _ref("Educação superior", "alto", ["8532", "8533"], ["faculdade", "universidade", "graduação", "pós-graduação"],
         model="B2C"),
    _ref("Escolas de idiomas", "medio", ["8593"], ["idiomas", "escola de idiomas", "curso de inglês"], model="B2C"),
    _ref("Imobiliárias", "alto", ["6821", "6822"], ["imobiliária", "imobiliaria", "corretor de imóveis", "imóveis"]),
    _ref("Concessionárias de veículos", "muito_alto", ["4511", "4512"], ["concessionária", "concessionaria", "veículos novos"],
         model="B2C"),
    _ref("Energia solar", "alto", ["3511", "3512", "4321"], ["energia solar", "fotovoltaica", "painéis solares"]),
    _ref("Móveis planejados", "alto", ["3101", "3102", "3103", "3104", "3109"],
         ["móveis planejados", "moveis planejados", "marcenaria", "móveis sob medida"], model="B2C"),
    _ref("Logística e transportes", "alto", ["49", "52"], ["logística", "logistica", "transportadora", "transporte de cargas"]),
    _ref("Atacado e distribuição", "alto", ["46"], ["atacado", "distribuidora", "distribuição", "distribuicao"]),
    _ref("Restaurantes", "baixo", ["5611", "5612"], ["restaurante", "lanchonete", "delivery", "cardápio", "cardapio"],
         model="B2C"),
    _ref("Academias", "baixo", ["9313"], ["academia", "musculação", "fitness"], model="B2C"),
    _ref("E-commerce de moda", "medio", ["4781"], ["moda", "e-commerce", "loja virtual", "vestuário", "vestuario"],
         model="B2C"),
    _ref("Turismo", "medio", ["79"], ["turismo", "agência de viagens", "agencia de viagens", "viagens"], model="B2C"),
    _ref("Seguros", "alto", ["6511", "6512", "6622"], ["seguros", "corretora de seguros", "seguradora"]),
    _ref("Agronegócio e insumos", "alto", ["0111", "0161", "4611", "4612", "4623"],
         ["agronegócio", "agronegocio", "insumos agrícolas", "defensivos", "sementes"]),
    _ref("Locação de equipamentos", "alto", ["77"], ["locação de equipamentos", "aluguel de máquinas", "locadora"]),
    _ref("Eventos", "medio", ["8230"], ["eventos", "organização de eventos", "cerimonial"], model="B2B2C"),
    _ref("Arquitetura", "medio", ["7111"], ["arquitetura", "arquiteto", "projetos arquitetônicos"]),
    _ref("Consultoria empresarial", "alto", ["7020"], ["consultoria empresarial", "gestão empresarial", "consultoria"]),
    _ref("Serviços de TI", "alto", ["6201", "6202", "6203", "6204", "6209"],
         ["tecnologia da informação", "consultoria em ti", "suporte de ti"]),
    _ref("Hotelaria", "medio", ["5510", "5590"], ["hotel", "pousada", "hospedagem"], model="B2C"),
    _ref("Laboratórios clínicos", "medio", ["8640"], ["laboratório", "laboratorio", "análises clínicas", "analises clinicas"],
         model="B2C"),
    _ref("Hospitais", "alto", ["8610"], ["hospital", "pronto-socorro", "pronto socorro"]),
    _ref("Telecomunicações", "alto", ["61"], ["provedor de internet", "telecomunicações", "telefonia"]),
    _ref("Publicidade e marketing", "alto", ["7311", "7319", "7320"],
         ["agência de publicidade", "agencia de publicidade", "marketing digital", "propaganda"]),
    _ref("Gráfica e impressão", "medio", ["1811", "1813"], ["gráfica", "grafica", "impressão", "impressao"]),
    _ref("Veterinária", "medio", ["7500"], ["veterinária", "veterinaria", "clínica veterinária"], model="B2C"),
    _ref("Pet shop", "baixo", ["4789"], ["pet shop", "banho e tosa", "ração"], model="B2C"),
    _ref("Recrutamento e RH", "medio", ["7810", "7820", "7830"],
         ["recrutamento", "seleção de pessoal", "recursos humanos", "terceirização de mão de obra"]),
    _ref("Segurança eletrônica", "medio", ["8020", "4329"], ["segurança eletrônica", "monitoramento", "alarme", "cftv"]),
    _ref("Limpeza e facilities", "medio", ["8121", "8129"], ["limpeza", "facilities", "conservação predial"]),
    _ref("Cursos e EdTech", "medio", ["8599"], ["cursos online", "treinamento corporativo", "edtech"]),
    _ref("Mineração", "alto", ["05", "06", "07", "08", "09"], ["mineração", "mineracao", "minério"]),
    _ref("Indústria farmacêutica", "alto", ["21"], ["farmacêutica", "farmaceutica", "medicamentos"]),
]


def seed_segment_references(db: Session) -> int:
    """Insere as referências iniciais se a tabela estiver vazia. Retorna quantas foram inseridas."""
    if db.scalar(select(func.count(SegmentReference.id))):
        return 0
    for item in SEED:
        db.add(SegmentReference(**item))
    db.flush()
    return len(SEED)


if __name__ == "__main__":  # pragma: no cover - execução manual
    from app.db import SessionLocal

    session = SessionLocal()
    try:
        n = seed_segment_references(session)
        session.commit()
        print(f"referências inseridas: {n}")
    finally:
        session.close()
