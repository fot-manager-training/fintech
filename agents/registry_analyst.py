"""
RegistryAnalystAgent v2 — анализирует код продукта, Класс ПО и описание деятельности.

v2: при неоднозначных данных использует LLM для контекстного анализа описания.
"""
import json as json_lib
import re

from core.base_agent import BaseAgent
from core.blackboard import Blackboard
from core.message import Message, MessageType
from tools.llm_client import ask as llm_ask


# Финансовые коды продукта — сильный сигнал (прямо финансовая деятельность)
FINTECH_OKVED_STRONG = {
    "64.19",  # Денежное посредничество прочее
    "64.92",  # Предоставление займов
    "64.99",  # Финансовые услуги прочие
    "66.11",  # Управление финансовыми рынками
    "66.12",  # Брокерская деятельность
    "66.19",  # Вспомогательная финансовая деятельность
}

# Околофинансовые коды — средний сигнал
FINTECH_OKVED_MEDIUM = {
    "65.12",  # Страхование (кроме жизни)
    "65.20",  # Перестрахование
    "66.21",  # Оценка рисков и ущерба
    "66.22",  # Деятельность страховых агентов
    "66.29",  # Прочая деятельность, связанная со страхованием
}

# ИТ-коды — слабый сигнал (финтех только в контексте финансов)
FINTECH_OKVED_IT = {
    "62.01",  # Разработка ПО
    "62.02",  # ИТ-консалтинг
    "63.11",  # Обработка данных
    "58.29",  # Издание прочего ПО
    "61.90",  # Прочая телекоммуникация
}

FINTECH_OKVED_PREFIXES = {"64.", "65.", "66."}

# Классы ПО из реестра — сильные финтех-сигналы
SOFTWARE_CLASS_FINTECH_STRONG = {
    "12.11",  # ПО для финансовой деятельности и банковского сектора
}

SOFTWARE_CLASS_FINTECH_MEDIUM = {
    "09.07",  # Средства финансового менеджмента, управления активами (ERP)
}

# Ключевые слова в описании класса ПО
SOFTWARE_CLASS_KEYWORDS = [
    "финансов", "банковск", "страхов", "платёж", "платеж",
    "кредит", "инвестиц", "биржев",
]

ACTIVITY_KEYWORDS_STRONG = [
    "платёж", "платеж", "эквайринг", "процессинг", "транзакция",
    "финтех", "fintech", "электронные деньги", "денежные переводы",
    "кредитный скоринг", "антифрод", "kyc", "aml",
    "крипто", "блокчейн", "токенизац",
]

ACTIVITY_KEYWORDS_NORMAL = [
    "кредитование", "займ", "финансирование", "страхование",
    "инвестиц", "брокерск", "расчёт", "расчет",
    "финансовые услуги", "банковск", "платформа",
    "шлюз", "gateway",
]


# ──────────────────────────────────────────────────────────────────
# LLM-промпт для анализа описания деятельности
# ──────────────────────────────────────────────────────────────────

REGISTRY_LLM_SYSTEM = """Ты эксперт по классификации ПО и компаний в сегменте FinTech.
Тебе дают реестровые данные: код продукта (ОКВЭД), класс ПО, описание деятельности.

Твоя задача — определить, относится ли это к финтеху, анализируя СМЫСЛ описания.

Ключевое: финтех = пересечение ТЕХНОЛОГИЙ и ФИНАНСОВ.
- "62.01 Разработка ПО" + описание "платёжный шлюз" → FinTech
- "62.01 Разработка ПО" + описание "CRM для логистики" → Не FinTech
- "64.19 Денежное посредничество" → скорее FinTech, но проверь описание

Ответь ТОЛЬКО в JSON без markdown:
{"verdict": "FinTech" или "Не FinTech", "confidence": 0.0-1.0, "reasoning": "анализ описания"}"""

REGISTRY_LLM_PROMPT = """Определи по реестровым данным, является ли продукт финтех-решением.

Компания: {company_name}
Название ПО: {software_name}
Код продукта (ОКВЭД): {okved}
Класс ПО: {software_class}
Код продукции (ОКПД): {product_code}
Описание деятельности: {activity_text}

Rule-based анализ:
- Score: {fintech_score}
- Найденные сигналы: {rule_reasons}

Проанализируй СМЫСЛ описания деятельности и Класса ПО. Что конкретно делает этот продукт?
Ответь в JSON: {{"verdict": "FinTech"/"Не FinTech", "confidence": 0.0-1.0, "reasoning": "..."}}"""


class RegistryAnalystAgent(BaseAgent):
    def __init__(self):
        super().__init__(
            name="RegistryAnalyst",
            role="Анализирует код продукта, Класс ПО и описание деятельности компании",
            weight=0.7,
        )

    def can_handle(self, blackboard: Blackboard) -> bool:
        data = blackboard.company_data
        return bool(data.get("okved") or data.get("activity_text")
                     or data.get("software_class") or data.get("product_code"))

    def process(self, blackboard: Blackboard) -> Message:
        data = blackboard.company_data
        okved = data.get("okved") or ""
        activity = data.get("activity_text") or ""
        software_class = data.get("software_class") or ""
        product_code = data.get("product_code") or ""

        reasons = []
        fintech_score = 0.0
        okved_match = None
        class_match = None
        activity_keywords_found = []

        memory = getattr(blackboard, '_memory', None)

        if okved:
            okved_clean = okved.strip()[:5]
            if okved_clean in FINTECH_OKVED_STRONG:
                fintech_score += 3.0
                okved_match = "exact"
                reasons.append(f"Код продукта {okved_clean} — прямая финансовая деятельность")
            elif okved_clean in FINTECH_OKVED_MEDIUM:
                fintech_score += 2.0
                okved_match = "exact"
                reasons.append(f"Код продукта {okved_clean} — околофинансовая деятельность")
            elif memory and memory.is_known_fintech_okved(okved_clean):
                fintech_score += 2.0
                okved_match = "learned"
                reasons.append(f"Код продукта {okved_clean} — подтверждён как финтех (из опыта)")
            elif okved_clean in FINTECH_OKVED_IT:
                fintech_score += 0.5
                okved_match = "it"
                reasons.append(f"Код продукта {okved_clean} — ИТ/разработка ПО (слабый сигнал без финансового контекста)")
            elif any(okved_clean.startswith(p) for p in FINTECH_OKVED_PREFIXES):
                fintech_score += 1.5
                okved_match = "prefix"
                reasons.append(f"Код продукта {okved_clean} — близок к финансовому перечню")

        if software_class:
            class_codes = re.findall(r'(\d{2}\.\d{2})', software_class)
            class_lower = software_class.lower()
            for code in class_codes:
                if code in SOFTWARE_CLASS_FINTECH_STRONG:
                    fintech_score += 3.0
                    class_match = "strong"
                    reasons.append(f"Класс ПО {code} — финансовая деятельность / банковский сектор")
                    break
                elif code in SOFTWARE_CLASS_FINTECH_MEDIUM:
                    fintech_score += 2.0
                    class_match = "medium"
                    reasons.append(f"Класс ПО {code} — околофинансовое ПО")
                    break
            if not class_match and memory:
                learned_code = memory.is_known_fintech_class(software_class)
                if learned_code:
                    fintech_score += 2.0
                    class_match = "learned"
                    reasons.append(f"Класс ПО {learned_code} — подтверждён как финтех (из опыта)")
            if not class_match:
                kw_found = [kw for kw in SOFTWARE_CLASS_KEYWORDS if kw in class_lower]
                if kw_found:
                    fintech_score += 1.5
                    class_match = "keyword"
                    reasons.append(f"Класс ПО содержит финтех-маркеры: {', '.join(kw_found[:3])}")

        if product_code:
            prod_codes = re.findall(r'(\d{2}\.\d{2})', product_code)
            for code in prod_codes:
                if code in FINTECH_OKVED_STRONG or code in FINTECH_OKVED_MEDIUM:
                    fintech_score += 1.5
                    reasons.append(f"Код продукции {code} — финансовая категория")
                    break

        full_text = " ".join(filter(None, [activity, software_class, product_code]))

        if full_text:
            act_lower = full_text.lower()
            strong_kw = [kw for kw in ACTIVITY_KEYWORDS_STRONG if kw in act_lower]
            normal_kw = [kw for kw in ACTIVITY_KEYWORDS_NORMAL if kw in act_lower]
            activity_keywords_found = strong_kw + normal_kw
            fintech_score += len(strong_kw) * 2.0 + len(normal_kw) * 1.0
            if strong_kw:
                reasons.append(f"Сильные финтех-маркеры в описании: {', '.join(strong_kw[:5])}")
            if normal_kw:
                reasons.append(f"Финансовые термины в описании: {', '.join(normal_kw[:5])}")

        criteria_details = {
            "okved_code": okved or "",
            "okved_match": okved_match,
            "software_class": software_class or "",
            "class_match": class_match,
            "activity_keywords": activity_keywords_found,
            "fintech_signals_count": round(fintech_score, 1),
        }

        # Rule-based вердикт
        if fintech_score >= 2.0:
            rule_confidence = min(0.55 + fintech_score * 0.06, 0.90)
            rule_verdict = "FinTech"
        elif fintech_score > 0:
            rule_verdict = None  # неоднозначно
            rule_confidence = 0.0
        else:
            rule_verdict = None
            rule_confidence = 0.0

        # LLM-анализ при неоднозначном результате или наличии текстовых данных
        has_text_data = bool(activity or software_class)
        needs_llm = (rule_verdict is None
                     or (rule_confidence < 0.80 and has_text_data)
                     or (okved_match == "it" and has_text_data))
        llm_result = None
        if needs_llm and has_text_data:
            llm_result = self._llm_analyze(data, fintech_score, reasons)

        if llm_result:
            criteria_details["llm_reasoning"] = llm_result.get("reasoning", "")
            llm_verdict = llm_result.get("verdict", "")
            llm_conf = llm_result.get("confidence", 0.5)

            if rule_verdict is None:
                verdict = llm_verdict
                confidence = round(llm_conf * 0.85, 2)
                reasons.append(f"LLM-анализ описания: {llm_result.get('reasoning', '')}")
            elif rule_verdict == llm_verdict:
                verdict = rule_verdict
                confidence = round(min(max(rule_confidence, llm_conf) + 0.05, 0.95), 2)
                reasons.append(f"LLM подтверждает: {llm_result.get('reasoning', '')}")
            else:
                # Конфликт: при точном коде доверяем правилам, иначе LLM
                if okved_match == "exact" or class_match == "strong":
                    verdict = rule_verdict
                    confidence = round(rule_confidence - 0.05, 2)
                    reasons.append(f"LLM не согласен ({llm_verdict}), но код точный")
                else:
                    verdict = llm_verdict
                    confidence = round(llm_conf * 0.80, 2)
                    reasons.append(f"LLM пересмотрел: {llm_result.get('reasoning', '')}")
        else:
            if rule_verdict is None:
                return Message(
                    sender=self.name,
                    receiver="orchestrator",
                    msg_type=MessageType.RESPONSE,
                    payload={
                        "abstain": True,
                        "reasons": reasons or ["Код продукта и описание не содержат финтех-признаков"],
                        "decision_path": "registry_analysis",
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
                "decision_path": "registry_analysis" + ("_llm" if llm_result else ""),
                "criteria_details": criteria_details,
            },
        )

    @staticmethod
    def _llm_analyze(data: dict, fintech_score: float, rule_reasons: list) -> dict | None:
        """LLM-анализ описания деятельности и реестровых данных."""
        prompt = REGISTRY_LLM_PROMPT.format(
            company_name=data.get("company_name") or "не указана",
            software_name=data.get("software_name") or "не указано",
            okved=data.get("okved") or "не указан",
            software_class=data.get("software_class") or "не указан",
            product_code=data.get("product_code") or "не указан",
            activity_text=data.get("activity_text") or "не указано",
            fintech_score=f"{fintech_score:.1f}",
            rule_reasons="; ".join(rule_reasons) if rule_reasons else "нет сигналов",
        )
        try:
            raw = llm_ask(prompt, system=REGISTRY_LLM_SYSTEM)
            raw = raw.strip().strip("```json").strip("```").strip()
            return json_lib.loads(raw)
        except Exception:
            return None

    def debate(self, opponent_message: Message, blackboard: Blackboard) -> Message:
        """LLM-дебаты: пересмотреть решение с учётом контр-аргументов."""
        own = self._get_own_response(blackboard) or {}
        if not own.get("verdict"):
            return super().debate(opponent_message, blackboard)

        counter_args = opponent_message.payload.get("counter_arguments", [])
        if not counter_args:
            return super().debate(opponent_message, blackboard)

        own_verdict = own["verdict"]
        own_conf = own.get("confidence", 0.5)
        criteria = own.get("criteria_details", {})

        prompt = (
            f"Ты — RegistryAnalyst, ты анализировал реестровые данные компании.\n"
            f"Твой вердикт: {own_verdict} (уверенность {own_conf:.0%}).\n"
            f"Твои данные: Код продукта={criteria.get('okved_code', '?')}, "
            f"Класс ПО={criteria.get('software_class', '?')}, "
            f"match={criteria.get('okved_match', 'нет')}.\n"
            f"Твои аргументы: {'; '.join(own.get('reasons', []))}\n\n"
            f"Другие агенты НЕ СОГЛАСНЫ. Их контр-аргументы:\n"
            f"{chr(10).join('- ' + a for a in counter_args)}\n\n"
            f"Учти: формальные коды (ОКВЭД, Класс ПО) — объективные данные. "
            f"Но ИТ-код 62.01 без финансового контекста — слабый аргумент.\n\n"
            f"Ответь в JSON: "
            f'{{"verdict": "FinTech"/"Не FinTech", "confidence": 0.0-1.0, '
            f'"reasoning": "почему ты изменил/сохранил мнение"}}'
        )

        try:
            raw = llm_ask(prompt, system=REGISTRY_LLM_SYSTEM)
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
                    "decision_path": "registry_analysis_debate_llm",
                    "criteria_details": criteria,
                },
            )
        except Exception:
            return self._rule_debate(own, counter_args, criteria)

    def _rule_debate(self, own: dict, counter_args: list, criteria: dict) -> Message:
        """Fallback: rule-based дебаты."""
        own_verdict = own["verdict"]
        own_conf = own.get("confidence", 0.5)
        okved_match = criteria.get("okved_match")
        class_match = criteria.get("class_match")

        own_strength = 0
        if okved_match == "exact":
            own_strength += 3
        elif okved_match == "prefix":
            own_strength += 2
        elif okved_match == "it":
            own_strength += 1
        if class_match == "strong":
            own_strength += 3
        elif class_match == "medium":
            own_strength += 2
        elif class_match == "keyword":
            own_strength += 1

        counter_text = " ".join(counter_args).lower()
        counter_strength = 0
        if "llm" in counter_text:
            counter_strength += 2
        strong_signals = [
            "финтех-маркеры на сайте", "сильные финтех-маркеры",
            "не-финтех сигналы", "не обнаружен",
        ]
        counter_strength += sum(1 for s in strong_signals if s in counter_text)

        if own_strength >= 5:
            penalty = min(counter_strength * 0.02, 0.06)
        elif own_strength >= 3:
            penalty = min(counter_strength * 0.04, 0.12)
        else:
            penalty = min(counter_strength * 0.06, 0.20)

        new_conf = round(max(own_conf - penalty, 0.30), 2)
        new_verdict = own_verdict
        if penalty >= 0.15 and own_strength <= 2 and counter_strength >= 4:
            new_verdict = "Не FinTech" if own_verdict == "FinTech" else "FinTech"
            new_conf = 0.45

        reasons = list(own.get("reasons", []))
        if new_verdict != own_verdict:
            reasons.append(f"После дебатов: сменил позицию (контр-сила={counter_strength})")
        elif penalty >= 0.05:
            reasons.append(f"После дебатов: уверенность снижена ({own_conf:.0%} → {new_conf:.0%})")

        return Message(
            sender=self.name,
            receiver="orchestrator",
            msg_type=MessageType.REVISION,
            payload={
                "verdict": new_verdict,
                "confidence": new_conf,
                "reasons": reasons,
                "decision_path": "registry_analysis_debate",
                "criteria_details": criteria,
            },
        )
