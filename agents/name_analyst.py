"""
NameAnalystAgent v2 — анализирует название компании/продукта на финтех-маркеры.

v2: при неоднозначных названиях (только weak-маркеры) использует LLM
для контекстной интерпретации. Отличает "Тинькофф Банк" (финтех) от
"Сбербанк Капитал" (традиционный банк).
"""
import json as json_lib

from core.base_agent import BaseAgent
from core.blackboard import Blackboard
from core.message import Message, MessageType
from tools.llm_client import ask as llm_ask


# Сильные маркеры — однозначно указывают на финтех
STRONG_NAME_KEYWORDS = [
    "финтех", "fintech", "пэй", "pay", "neobank", "необанк",
    "эквайр", "acquir", "процессинг", "processing",
    "крипто", "crypto", "блокчейн", "blockchain",
    "bnpl", "рассрочка",
    "qiwi", "киви", "юmoney", "юмани", "яндекс пэй", "сбпэй",
    "антифрод", "antifraud", "скоринг", "scoring",
    "кошелёк", "кошелек", "wallet",
    "микрозайм", "микрофинанс", "мфо", "мкк",
    "мобильный банк", "цифровой банк", "онлайн-банк", "интернет-банк",
    "платёжн", "платежн",  # платёжная система, платежный шлюз
    "торговый эквайринг",
]

# Слабые маркеры — могут быть финтех, но не обязательно (обычные банки, страховые и т.д.)
WEAK_NAME_KEYWORDS = [
    "банк", "bank", "кредит", "credit", "займ", "loan",
    "страхов", "insur", "инвест", "invest", "брокер", "broker",
    "биржа", "exchange", "финансов", "financ",
    "платёж", "платеж", "оплат",
    "денеж", "cash", "транзакц", "transact", "расчёт", "расчет",
    "перевод", "transfer",
]

# Ключевые слова для названия ПО
SOFTWARE_KEYWORDS_STRONG = [
    "платёж", "платеж", "pay", "пэй", "эквайринг", "acquiring",
    "процессинг", "processing", "финтех", "fintech",
    "крипто", "crypto", "блокчейн", "blockchain", "wallet", "кошелёк",
    "скоринг", "scoring", "антифрод", "antifraud",
    "bnpl", "рассрочка", "кредитн", "займ",
    "инвест", "invest", "брокер", "broker",
    "банк", "bank",
    "страхов", "insur",
]


# ──────────────────────────────────────────────────────────────────
# LLM-промпт для интерпретации названий
# ──────────────────────────────────────────────────────────────────

NAME_LLM_SYSTEM = """Ты эксперт по финтех-индустрии. Тебе дают название компании и/или её ПО.
Определи, указывает ли название на финтех-деятельность.

Важные нюансы:
- "Тинькофф Банк" → FinTech (цифровой банк, технологический фокус)
- "Сбербанк" → Не FinTech (традиционный банк, хотя есть тех-подразделения)
- "ООО Финансовые технологии" → FinTech (прямое указание)
- "ООО Страховой Брокер" → Не FinTech (традиционный бизнес)
- "PayKeeper" → FinTech (платёжный сервис)
- "ООО Банковское оборудование" → Не FinTech (оборудование, не технологии)

Ответь ТОЛЬКО в JSON без markdown:
{"verdict": "FinTech" или "Не FinTech", "confidence": 0.0-1.0, "reasoning": "почему название указывает/не указывает на финтех"}"""

NAME_LLM_PROMPT = """Определи по названию, является ли это финтех-компанией или продуктом.

Название компании: {company_name}
Название ПО/продукта: {software_name}

Найденные маркеры в названии:
- Сильные: {strong_markers}
- Слабые (общие финансовые термины): {weak_markers}

ВАЖНО: слово "банк" в названии — не всегда финтех. Отличай:
- Цифровой/мобильный банк (финтех) vs традиционный банк (не финтех)
- Платёжный сервис (финтех) vs просто приём оплаты (не финтех)

Ответь в JSON: {{"verdict": "FinTech"/"Не FinTech", "confidence": 0.0-1.0, "reasoning": "..."}}"""


class NameAnalystAgent(BaseAgent):
    def __init__(self):
        super().__init__(
            name="NameAnalyst",
            role="Анализирует название компании и ПО на финтех-маркеры",
            weight=1.8,
        )

    def can_handle(self, blackboard: Blackboard) -> bool:
        data = blackboard.company_data
        return bool(data.get("company_name") or data.get("software_name"))

    def process(self, blackboard: Blackboard) -> Message:
        data = blackboard.company_data
        company_name = data.get("company_name") or ""
        software_name = data.get("software_name") or ""

        # Раздельный поиск сильных и слабых маркеров
        company_strong = self._find_keywords(company_name, STRONG_NAME_KEYWORDS)
        company_weak = self._find_keywords(company_name, WEAK_NAME_KEYWORDS)
        company_weak = [w for w in company_weak if w not in company_strong]

        software_found = self._find_keywords(software_name, SOFTWARE_KEYWORDS_STRONG)

        all_strong = list(set(company_strong + software_found))
        all_weak = list(set(company_weak))
        all_found = list(set(all_strong + all_weak))

        criteria_details = {
            "company_name_keywords": list(set(company_strong + company_weak)),
            "software_name_keywords": software_found,
            "strong_markers": all_strong,
            "weak_markers": all_weak,
            "total_matches": len(all_found),
        }

        if all_strong:
            rule_verdict = "FinTech"
            rule_confidence = min(0.80 + len(all_strong) * 0.03, 0.95)
            reasons = []
            if company_strong:
                reasons.append(f"Название компании содержит финтех-маркеры: {', '.join(company_strong)}")
            if software_found:
                reasons.append(f"Название ПО содержит финтех-маркеры: {', '.join(software_found)}")
            if company_weak:
                reasons.append(f"Также найдены: {', '.join(company_weak)}")
        elif all_weak:
            rule_verdict = "FinTech"
            rule_confidence = min(0.55 + len(all_weak) * 0.03, 0.70)
            reasons = [f"Название содержит общие финансовые термины: {', '.join(all_weak)}"]
        else:
            rule_verdict = None
            rule_confidence = 0.0
            reasons = ["Финтех-маркеры в названии не найдены"]

        # LLM-анализ: при слабых маркерах или пограничной уверенности
        needs_llm = (all_weak and not all_strong) or (rule_confidence > 0 and rule_confidence < 0.80)
        llm_result = None
        if needs_llm:
            llm_result = self._llm_analyze(
                company_name, software_name, all_strong, all_weak,
            )

        if llm_result:
            criteria_details["llm_reasoning"] = llm_result.get("reasoning", "")
            llm_verdict = llm_result.get("verdict", "")
            llm_conf = llm_result.get("confidence", 0.5)

            if rule_verdict is None:
                verdict = llm_verdict
                confidence = round(llm_conf * 0.85, 2)
                reasons.append(f"LLM-анализ названия: {llm_result.get('reasoning', '')}")
            elif rule_verdict == llm_verdict:
                verdict = rule_verdict
                confidence = round(min(max(rule_confidence, llm_conf) + 0.03, 0.95), 2)
                reasons.append(f"LLM подтверждает: {llm_result.get('reasoning', '')}")
            else:
                # LLM не согласен — при weak маркерах доверяем LLM больше
                if not all_strong:
                    verdict = llm_verdict
                    confidence = round(llm_conf * 0.80, 2)
                    reasons.append(f"LLM пересмотрел: {llm_result.get('reasoning', '')}")
                else:
                    verdict = rule_verdict
                    confidence = round(rule_confidence - 0.05, 2)
                    reasons.append(f"LLM не согласен ({llm_verdict}), но маркеры сильные")
        else:
            if rule_verdict is None:
                return Message(
                    sender=self.name,
                    receiver="orchestrator",
                    msg_type=MessageType.RESPONSE,
                    payload={
                        "abstain": True,
                        "reasons": reasons,
                        "decision_path": "name_analysis",
                        "criteria_details": criteria_details,
                    },
                )
            verdict = rule_verdict
            confidence = rule_confidence

        return Message(
            sender=self.name,
            receiver="orchestrator",
            msg_type=MessageType.RESPONSE,
            payload={
                "verdict": verdict,
                "confidence": round(confidence, 2),
                "reasons": reasons,
                "decision_path": "name_analysis" + ("_llm" if llm_result else ""),
                "criteria_details": criteria_details,
            },
        )

    @staticmethod
    def _llm_analyze(company_name: str, software_name: str,
                     strong_markers: list, weak_markers: list) -> dict | None:
        """LLM-интерпретация названий."""
        prompt = NAME_LLM_PROMPT.format(
            company_name=company_name or "не указано",
            software_name=software_name or "не указано",
            strong_markers=", ".join(strong_markers) if strong_markers else "нет",
            weak_markers=", ".join(weak_markers) if weak_markers else "нет",
        )
        try:
            raw = llm_ask(prompt, system=NAME_LLM_SYSTEM)
            raw = raw.strip().strip("```json").strip("```").strip()
            return json_lib.loads(raw)
        except Exception:
            return None

    def debate(self, opponent_message: Message, blackboard: Blackboard) -> Message:
        """LLM-дебаты: пересмотреть решение с контр-аргументами."""
        own = self._get_own_response(blackboard) or {}
        if not own.get("verdict"):
            return super().debate(opponent_message, blackboard)

        counter_args = opponent_message.payload.get("counter_arguments", [])
        if not counter_args:
            return super().debate(opponent_message, blackboard)

        own_verdict = own["verdict"]
        own_conf = own.get("confidence", 0.5)
        criteria = own.get("criteria_details", {})
        has_strong = bool(criteria.get("strong_markers"))

        data = blackboard.company_data
        prompt = (
            f"Ты — NameAnalyst, ты анализировал название компании.\n"
            f"Компания: {data.get('company_name', '?')}\n"
            f"ПО: {data.get('software_name', '?')}\n"
            f"Твой вердикт: {own_verdict} (уверенность {own_conf:.0%}).\n"
            f"Маркеры: сильные={criteria.get('strong_markers', [])}, "
            f"слабые={criteria.get('weak_markers', [])}.\n"
            f"Твои аргументы: {'; '.join(own.get('reasons', []))}\n\n"
            f"Другие агенты НЕ СОГЛАСНЫ:\n"
            f"{chr(10).join('- ' + a for a in counter_args)}\n\n"
            f"Учти: название — это лишь один из сигналов. Если данные "
            f"с сайта или из реестра противоречат — это весомо.\n\n"
            f"Ответь в JSON: "
            f'{{"verdict": "FinTech"/"Не FinTech", "confidence": 0.0-1.0, '
            f'"reasoning": "почему ты изменил/сохранил мнение"}}'
        )

        try:
            raw = llm_ask(prompt, system=NAME_LLM_SYSTEM)
            raw = raw.strip().strip("```json").strip("```").strip()
            parsed = json_lib.loads(raw)

            new_verdict = parsed.get("verdict", own_verdict)
            new_conf = round(float(parsed.get("confidence", own_conf)), 2)
            reasoning = parsed.get("reasoning", "")

            reasons = list(own.get("reasons", []))
            reasons.append(f"После дебатов (LLM): {reasoning}")

            return Message(
                sender=self.name,
                receiver="orchestrator",
                msg_type=MessageType.REVISION,
                payload={
                    "verdict": new_verdict,
                    "confidence": new_conf,
                    "reasons": reasons,
                    "decision_path": "name_analysis_debate_llm",
                    "criteria_details": criteria,
                },
            )
        except Exception:
            return self._rule_debate(own, counter_args, has_strong)

    def _rule_debate(self, own: dict, counter_args: list, has_strong: bool) -> Message:
        """Fallback: rule-based дебаты."""
        own_verdict = own["verdict"]
        own_conf = own.get("confidence", 0.5)
        criteria = own.get("criteria_details", {})

        counter_text = " ".join(counter_args).lower()
        strong_counter_signals = [
            "сильные финтех-маркеры", "финтех-перечень",
            "llm-эксперт", "финтех-маркеры на сайте",
            "не-финтех сигналы", "не относится к финтех",
        ]
        counter_strength = sum(1 for s in strong_counter_signals if s in counter_text)

        if has_strong:
            penalty = min(counter_strength * 0.03, 0.10)
        else:
            penalty = min(counter_strength * 0.06, 0.20)

        new_conf = round(max(own_conf - penalty, 0.30), 2)

        reasons = list(own.get("reasons", []))
        if penalty >= 0.05:
            reasons.append(f"После дебатов: уверенность снижена ({own_conf:.0%} → {new_conf:.0%})")

        return Message(
            sender=self.name,
            receiver="orchestrator",
            msg_type=MessageType.REVISION,
            payload={
                "verdict": own_verdict,
                "confidence": new_conf,
                "reasons": reasons,
                "decision_path": "name_analysis_debate",
                "criteria_details": criteria,
            },
        )

    @staticmethod
    def _find_keywords(text: str, keywords: list[str]) -> list[str]:
        if not text:
            return []
        text_lower = text.lower()
        return [kw for kw in keywords if kw in text_lower]
