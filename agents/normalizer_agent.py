"""
NormalizerAgent — нормализует произвольный вход в единый dict.
Переиспользует логику из агент-claude/agents/agent1_normalizer.py.
"""
import re
from pathlib import Path

from core.base_agent import BaseAgent
from core.blackboard import Blackboard
from core.message import Message, MessageType


# Порядок важен: более специфичные поля идут первыми
# (software_name до company_name, чтобы "software_name" не попал в "name" → company_name)
FIELD_SYNONYMS_ORDERED = [
    ("inn", ["инн", "inn", "tax_id", "ИНН", "иин", "inn_kpp", "идентификационный номер"]),
    ("software_name", ["software_name", "наименование по", "наименование пo", "название по",
                       "наименование программного обеспечения", "название программного"]),
    ("company_name", ["company_name", "компания", "название компании", "name", "организация",
                      "наименование (фио) правообладателя",
                      "сокращенное наименование (фио)", "сокращенное наименование", "фирма"]),
    ("website", ["сайт", "website", "url", "site", "web", "адрес сайта",
                 "сайт с документацией"]),
    ("website_fallback", ["ссылка на стоимость", "ссылка"]),
    ("okved", ["оквэд", "okved", "код оквэд", "activity_code", "оквэд правообладателя"]),
    ("software_class", ["класс по", "класс программного обеспечения"]),
    ("product_code", ["код продукции", "окпд", "код окпд"]),
    ("site_text", ["site_text", "текст сайта", "текст с сайта"]),
    ("activity_text", ["описание", "деятельность", "вид деятельности", "activity",
                       "description", "activity_text"]),
]


def _match_column(col_name: str) -> str | None:
    col_lower = col_name.strip().lower()
    # Сначала ищем точное совпадение (приоритет)
    for field, synonyms in FIELD_SYNONYMS_ORDERED:
        for syn in synonyms:
            if syn.lower() == col_lower:
                return field
    # Потом ищем вхождение
    for field, synonyms in FIELD_SYNONYMS_ORDERED:
        for syn in synonyms:
            if syn.lower() in col_lower or col_lower in syn.lower():
                return field
    return None


def _parse_text(text: str) -> dict:
    result: dict = {}
    inn_match = re.search(r'\b(\d{10}|\d{12})\b', text)
    if inn_match:
        result["inn"] = inn_match.group(1)
    site_match = re.search(r'(https?://[^\s,]+|[a-zA-Z0-9\-]+\.[a-z]{2,}(?:/[^\s,]*)?)', text)
    if site_match:
        result["website"] = site_match.group(1)
    okved_matches = re.findall(r'\b\d{2}\.\d{2,3}(?:\.\d+)?\b', text)
    if okved_matches:
        result["okved"] = okved_matches[0]
    result["activity_text"] = text.strip()
    if "inn" not in result and "website" not in result and "okved" not in result:
        result["company_name"] = text.strip()
    return result


def _parse_dict(data: dict) -> dict:
    result: dict = {}
    for col, val in data.items():
        field = _match_column(str(col))
        if field:
            val_str = str(val).strip()
            # Не перезатираем непустое значение (приоритет первого совпадения)
            if field in result and result[field] and result[field] != "nan":
                continue
            result[field] = val_str
        else:
            result[col] = val
    # website_fallback → website если website пуст
    fallback = result.pop("website_fallback", None)
    if fallback and fallback != "nan":
        if not result.get("website") or result["website"] == "nan":
            result["website"] = fallback
    return result


class NormalizerAgent(BaseAgent):
    def __init__(self):
        super().__init__(
            name="Normalizer",
            role="Нормализует произвольный вход в единый формат",
            weight=0,
        )

    def can_handle(self, blackboard: Blackboard) -> bool:
        return True

    def process(self, blackboard: Blackboard, raw_input=None) -> Message:
        """Нормализует raw_input. Принимает raw_input как параметр (а не из blackboard)."""
        if raw_input is None:
            raw_input = blackboard.company_data

        if isinstance(raw_input, dict):
            result = _parse_dict(raw_input)
        elif isinstance(raw_input, str):
            p = Path(raw_input)
            if p.exists() and p.suffix in (".xlsx", ".xls", ".csv"):
                result = {"file_path": str(p)}
            else:
                result = _parse_text(raw_input)
        else:
            result = {"error": f"Неподдерживаемый тип: {type(raw_input)}"}

        # Гарантируем все стандартные поля
        # Убираем fallback-поле перед финализацией
        result.pop("website_fallback", None)
        for field in ("inn", "company_name", "software_name", "website", "okved",
                      "software_class", "product_code", "activity_text"):
            result.setdefault(field, None)

        return Message(
            sender=self.name,
            receiver="orchestrator",
            msg_type=MessageType.RESPONSE,
            payload=result,
        )
