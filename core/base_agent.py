"""
Абстрактный базовый класс агента.

Каждый агент:
- имеет имя и роль
- решает, может ли обработать текущий контекст (can_handle)
- обрабатывает запрос (process)
- общается через Message
"""
from abc import ABC, abstractmethod
from .message import Message, MessageType
from .blackboard import Blackboard


class BaseAgent(ABC):
    """Базовый класс для всех агентов системы."""

    def __init__(self, name: str, role: str, weight: float = 1.0):
        self.name = name
        self.role = role
        self.weight = weight  # вес голоса при консенсусе

    @abstractmethod
    def can_handle(self, blackboard: Blackboard) -> bool:
        """Агент решает, может ли он обработать текущие данные."""
        ...

    @abstractmethod
    def process(self, blackboard: Blackboard) -> Message:
        """Основная логика агента. Читает blackboard, возвращает Message с результатом."""
        ...

    def debate(self, opponent_message: Message, blackboard: Blackboard) -> Message:
        """Пересмотреть решение после получения аргументов оппонента.
        По умолчанию агент не меняет мнения."""
        own_response = self._get_own_response(blackboard)
        return Message(
            sender=self.name,
            receiver=opponent_message.sender,
            msg_type=MessageType.REVISION,
            payload=own_response if own_response else {"verdict": None, "confidence": 0},
        )

    def _get_own_response(self, blackboard: Blackboard) -> dict | None:
        """Получить свой последний ответ с доски."""
        for msg in reversed(blackboard.messages):
            if msg.sender == self.name and msg.msg_type == MessageType.RESPONSE:
                return msg.payload
        return None

    def __repr__(self) -> str:
        return f"<{self.name} ({self.role})>"
