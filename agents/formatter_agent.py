"""
FormatterAgent — форматирует финальный результат консенсуса.
"""
from core.base_agent import BaseAgent
from core.blackboard import Blackboard
from core.message import Message, MessageType


RISK_LABELS = {"low": "Низкий", "medium": "Средний", "high": "Высокий"}
VERDICT_EMOJI = {"FinTech": "✅", "Не FinTech": "❌", "Требует проверки": "⚠️"}

# Порог: при confidence ниже этого значения — «Требует проверки»
UNCERTAIN_THRESHOLD = 0.60


def _recommended_products(verdict: str) -> list[str]:
    if verdict == "FinTech":
        return ["Эквайринг", "Платёжный шлюз", "API-интеграция", "Рассрочный проект"]
    return []


class FormatterAgent(BaseAgent):
    def __init__(self):
        super().__init__(
            name="Formatter",
            role="Форматирует финальный результат в JSON и текст",
            weight=0,
        )

    def can_handle(self, blackboard: Blackboard) -> bool:
        return blackboard.has_consensus()

    def process(self, blackboard: Blackboard) -> Message:
        result = blackboard.final_result or {}
        data = blackboard.company_data

        verdict = result.get("verdict", "Не определено")
        confidence = result.get("confidence", 0.0)
        reasons = result.get("reasons", [])
        voting = result.get("voting_details", {})

        # Если уверенность слишком низкая — помечаем как «Требует проверки»
        if confidence < UNCERTAIN_THRESHOLD:
            segment = "Требует проверки"
        else:
            segment = verdict

        # Определяем risk_level по confidence
        if confidence >= 0.80:
            risk_level = "low"
        elif confidence >= 0.60:
            risk_level = "medium"
        else:
            risk_level = "high"

        # Собираем информацию о воздержавшихся агентах
        abstained_details = {}
        for agent_name, ab_data in blackboard.abstained.items():
            abstained_details[agent_name] = {
                "reasons": ab_data.get("reasons", []),
                "criteria_details": ab_data.get("criteria_details", {}),
            }

        # Собираем criteria_details из всех агентов (голосовавших + воздержавшихся)
        all_criteria = {}
        # Из voting_details (если был консенсус)
        for agent_name, v in voting.items():
            cd = v.get("criteria_details", {})
            if cd:
                all_criteria[agent_name] = cd
        # Из board.verdicts напрямую (на случай early exit без консенсуса)
        for agent_name, v in blackboard.verdicts.items():
            if agent_name not in all_criteria:
                cd = v.get("criteria_details", {})
                if cd:
                    all_criteria[agent_name] = cd
        # Из воздержавшихся
        for agent_name, ab_data in blackboard.abstained.items():
            if agent_name not in all_criteria:
                cd = ab_data.get("criteria_details", {})
                if cd:
                    all_criteria[agent_name] = cd

        # Генерируем человекочитаемое обоснование
        justification = self._build_justification(verdict, confidence, voting, abstained_details, all_criteria, data)

        result_json = {
            "segment": segment,
            "simulation": True,
            "original_verdict": verdict,
            "confidence": confidence,
            "risk_level": risk_level,
            "decision_path": result.get("decision_path", "consensus"),
            "reasons": reasons,
            "justification": justification,
            "recommended_products": _recommended_products(verdict),
            "voting_details": voting,
            "abstained_details": abstained_details,
            "all_criteria": all_criteria,
            "company_info": {
                "company_name": data.get("company_name"),
                "software_name": data.get("software_name"),
                "inn": data.get("inn"),
                "website": data.get("website"),
                "okved": data.get("okved"),
                "software_class": data.get("software_class"),
                "product_code": data.get("product_code"),
                "activity_text": data.get("activity_text"),
            },
        }

        result_text = self._format_text(result_json, data)

        return Message(
            sender=self.name,
            receiver="orchestrator",
            msg_type=MessageType.INFO,
            payload={
                "result_json": result_json,
                "result_text": result_text,
            },
        )

    def _format_text(self, result: dict, data: dict) -> str:
        verdict = result["segment"]
        original_verdict = result.get("original_verdict", verdict)
        confidence = result["confidence"]
        risk = result["risk_level"]
        reasons = result["reasons"]
        voting = result.get("voting_details", {})
        abstained = result.get("abstained_details", {})
        products = result.get("recommended_products", [])

        emoji = VERDICT_EMOJI.get(verdict, "❓")
        risk_label = RISK_LABELS.get(risk, risk)

        lines = [
            "=" * 55,
            "  МУЛЬТИАГЕНТНАЯ КЛАССИФИКАЦИЯ",
            "=" * 55,
            "",
            f"Компания:    {data.get('company_name') or 'не указана'}",
            f"ИНН:         {data.get('inn') or 'не указан'}",
            f"Сайт:        {data.get('website') or 'не указан'}",
            f"Код продукта: {data.get('okved') or 'не указан'}",
            "",
            "─" * 55,
            f"Сегмент:     {emoji} {verdict}",
            f"Уверенность: {confidence * 100:.0f}%",
            f"Риск:        {risk_label}",
            "─" * 55,
        ]

        if voting:
            lines.append("")
            lines.append("Голосование агентов:")
            for agent_name, v in voting.items():
                vote_emoji = "✅" if v["verdict"] == "FinTech" else "❌"
                lines.append(
                    f"  {vote_emoji} {agent_name}: {v['verdict']} "
                    f"(conf={v['confidence']:.0%}, вес={v['weight']:.1f}, "
                    f"score={v['weighted_score']:.2f})"
                )
                # Показать детали критериев
                cd = v.get("criteria_details", {})
                if cd:
                    self._append_criteria(lines, agent_name, cd)

        if abstained:
            lines.append("")
            lines.append("Воздержавшиеся агенты:")
            for agent_name, ab in abstained.items():
                ab_reasons = ab.get("reasons", [])
                lines.append(f"  ⚪ {agent_name}: {'; '.join(ab_reasons)}")
                cd = ab.get("criteria_details", {})
                if cd:
                    self._append_criteria(lines, agent_name, cd)

        if reasons:
            lines.append("")
            lines.append("Обоснование:")
            for r in reasons:
                lines.append(f"  • {r}")

        if products:
            lines.append("")
            lines.append("Рекомендуемые продукты:")
            for p in products:
                lines.append(f"  → {p}")

        lines.append("=" * 55)
        return "\n".join(lines)

    @staticmethod
    def _build_justification(verdict: str, confidence: float, voting: dict,
                             abstained: dict, all_criteria: dict, data: dict) -> str:
        """Генерирует чёткое человекочитаемое обоснование решения."""
        parts = []
        company = data.get("company_name") or data.get("software_name") or "Компания"

        if verdict == "FinTech":
            parts.append(f'"{company}" классифицирована как FinTech по следующим основаниям:')
        else:
            parts.append(f'"{company}" классифицирована как Не FinTech по следующим основаниям:')

        idx = 1
        # Анализ названия
        name_cd = all_criteria.get("NameAnalyst", {})
        strong_markers = name_cd.get("strong_markers", [])
        weak_markers = name_cd.get("weak_markers", [])
        soft_kw = name_cd.get("software_name_keywords", [])
        if strong_markers or soft_kw:
            all_strong = list(set(strong_markers + soft_kw))
            parts.append(f"{idx}. В названии найдены финтех-маркеры: {', '.join(all_strong)}")
            idx += 1
        if weak_markers:
            parts.append(f"{idx}. В названии найдены общие финансовые термины: {', '.join(weak_markers)} (слабый сигнал)")
            idx += 1
        if not strong_markers and not weak_markers and not soft_kw:
            if "NameAnalyst" in abstained or "NameAnalyst" in all_criteria:
                parts.append(f"{idx}. В названии финтех-маркеры не обнаружены")
                idx += 1

        # Анализ сайта
        web_cd = all_criteria.get("WebAnalyst", {})
        if web_cd.get("site_available") is False:
            parts.append(f"{idx}. Сайт компании недоступен — анализ содержимого невозможен")
            idx += 1
        elif web_cd:
            strong_web = web_cd.get("strong_keywords", [])
            ft_kw = web_cd.get("fintech_keywords", [])
            nft = web_cd.get("non_fintech_signals", [])
            if strong_web:
                parts.append(f"{idx}. На сайте найдены сильные финтех-маркеры: {', '.join(strong_web[:5])}")
                idx += 1
            if ft_kw and not strong_web:
                parts.append(f"{idx}. На сайте найдены финтех-ключевые слова ({len(ft_kw)}): {', '.join(ft_kw[:8])}")
                idx += 1
            elif ft_kw and strong_web:
                other_kw = [w for w in ft_kw if w not in strong_web]
                if other_kw:
                    parts.append(f"{idx}. Также на сайте: {', '.join(other_kw[:5])}")
                    idx += 1
            if nft:
                parts.append(f"{idx}. На сайте обнаружены не-финтех сигналы: {', '.join(nft)}")
                idx += 1
            if web_cd.get("has_api_sdk") and strong_web:
                parts.append(f"{idx}. На сайте обнаружена API/SDK интеграция в финтех-контексте")
                idx += 1
            if not ft_kw and not nft:
                parts.append(f"{idx}. На сайте финтех-ключевые слова не найдены")
                idx += 1

        # Анализ Код продукта
        okved_cd = all_criteria.get("RegistryAnalyst", {})
        okved_code = okved_cd.get("okved_code", "")
        okved_match = okved_cd.get("okved_match")
        class_match = okved_cd.get("class_match")
        sw_class = okved_cd.get("software_class", "")
        if okved_match == "exact":
            parts.append(f"{idx}. Код продукта {okved_code} входит в финтех-перечень")
            idx += 1
        elif okved_match == "prefix":
            parts.append(f"{idx}. Код продукта {okved_code} близок к финтех-перечню (совпадение по префиксу)")
            idx += 1
        elif okved_match == "it":
            parts.append(f"{idx}. Код продукта {okved_code} — ИТ/разработка ПО (слабый сигнал, финтех только в сочетании с другими факторами)")
            idx += 1
        elif okved_code:
            parts.append(f"{idx}. Код продукта {okved_code} не относится к финтех-перечню")
            idx += 1
        # Класс ПО
        if class_match == "strong":
            parts.append(f"{idx}. Класс ПО указывает на финансовую деятельность: {sw_class}")
            idx += 1
        elif class_match == "medium":
            parts.append(f"{idx}. Класс ПО связан с финансовой сферой: {sw_class}")
            idx += 1
        elif class_match == "keyword":
            parts.append(f"{idx}. В описании Класса ПО найдены финансовые термины")
            idx += 1
        elif sw_class and not class_match:
            parts.append(f"{idx}. Класс ПО не связан с финтехом: {sw_class}")
            idx += 1

        # LLM-reasoning от каждого агента (v2: все агенты думают)
        for agent_name, agent_cd in all_criteria.items():
            llm_r = agent_cd.get("llm_reasoning", "")
            if llm_r:
                parts.append(f"{idx}. {agent_name} (LLM-анализ): {llm_r}")
                idx += 1

        # Арбитр
        arbiter_vote = voting.get("Arbiter", {})
        if arbiter_vote:
            parts.append(f"{idx}. Арбитр: {arbiter_vote.get('verdict', '?')} "
                         f"(уверенность {arbiter_vote.get('confidence', 0):.0%})")
            idx += 1

        # Итог
        parts.append(f"\nИтоговая уверенность: {confidence:.0%}")

        return "\n".join(parts)

    @staticmethod
    def _append_criteria(lines: list[str], agent_name: str, cd: dict) -> None:
        """Добавляет детализацию критериев агента в текстовый вывод."""
        if "NameAnalyst" in agent_name:
            comp_kw = cd.get("company_name_keywords", [])
            soft_kw = cd.get("software_name_keywords", [])
            if comp_kw:
                lines.append(f"      Ключевые слова в названии компании: {', '.join(comp_kw)}")
            if soft_kw:
                lines.append(f"      Ключевые слова в названии ПО: {', '.join(soft_kw)}")
        elif "WebAnalyst" in agent_name:
            ft_kw = cd.get("fintech_keywords", [])
            nft = cd.get("non_fintech_signals", [])
            if ft_kw:
                lines.append(f"      Финтех-ключевые слова на сайте: {', '.join(ft_kw[:10])}")
            if nft:
                lines.append(f"      Не-финтех сигналы: {', '.join(nft)}")
            if cd.get("has_api_sdk"):
                lines.append("      Обнаружена API/SDK интеграция")
            if cd.get("has_mobile_app"):
                lines.append("      Мобильное приложение найдено")
            if not cd.get("site_available"):
                lines.append("      Сайт недоступен")
            lines.append(f"      Score: {cd.get('score', 0)}")
        elif "RegistryAnalyst" in agent_name:
            okved_code = cd.get("okved_code", "")
            okved_match = cd.get("okved_match")
            sw_class = cd.get("software_class", "")
            class_match = cd.get("class_match")
            act_kw = cd.get("activity_keywords", [])
            if okved_code:
                match_label = {"exact": "точное совпадение", "prefix": "по префиксу"}.get(okved_match, "нет совпадения")
                lines.append(f"      Код продукта {okved_code}: {match_label}")
            if sw_class:
                class_label = {"strong": "финтех", "medium": "околофинтех", "keyword": "по ключевым словам"}.get(class_match, "нет совпадения")
                lines.append(f"      Класс ПО: {sw_class} ({class_label})")
            if act_kw:
                lines.append(f"      Ключевые слова в описании: {', '.join(act_kw[:5])}")
