"""
Blackboard — общая доска, через которую агенты обмениваются данными.

- company_data: исходные данные о компании (нормализованные)
- messages: история всех сообщений
- verdicts: словарь {agent_name: {verdict, confidence, reasons, ...}}
- final_result: финальный результат после консенсуса
"""
from dataclasses import dataclass, field
from typing import Any


@dataclass
class Blackboard:
    company_data: dict[str, Any] = field(default_factory=dict)
    messages: list = field(default_factory=list)
    verdicts: dict[str, dict] = field(default_factory=dict)
    abstained: dict[str, dict] = field(default_factory=dict)  # данные от воздержавшихся агентов
    final_result: dict[str, Any] | None = None
    metadata: dict[str, Any] = field(default_factory=dict)

    def add_message(self, message) -> None:
        self.messages.append(message)

    def set_verdict(self, agent_name: str, verdict_data: dict) -> None:
        self.verdicts[agent_name] = verdict_data

    def get_verdict(self, agent_name: str) -> dict | None:
        return self.verdicts.get(agent_name)

    def has_consensus(self) -> bool:
        return self.final_result is not None

    def get_all_verdicts(self) -> dict[str, dict]:
        return dict(self.verdicts)

    def get_conflicting_verdicts(self) -> tuple[list[str], list[str]]:
        """Возвращает (fintech_agents, not_fintech_agents) — списки агентов с противоположными мнениями."""
        fintech = []
        not_fintech = []
        for name, v in self.verdicts.items():
            if v.get("verdict") == "FinTech":
                fintech.append(name)
            elif v.get("verdict") == "Не FinTech":
                not_fintech.append(name)
        return fintech, not_fintech
