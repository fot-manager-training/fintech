"""
Формат сообщений между агентами.

Каждое сообщение содержит:
- sender: кто отправил
- receiver: кому (или "broadcast")
- msg_type: тип сообщения (запрос, ответ, дебаты и т.д.)
- payload: произвольные данные
"""
from dataclasses import dataclass, field
from enum import Enum
from datetime import datetime
from typing import Any


class MessageType(Enum):
    REQUEST = "request"           # оркестратор → агент: "проанализируй"
    RESPONSE = "response"         # агент → оркестратор: результат анализа
    DEBATE = "debate"             # агент → агент: "я не согласен, вот мои аргументы"
    REVISION = "revision"         # агент пересмотрел своё решение после дебатов
    CONSENSUS = "consensus"       # консенсус-агент → оркестратор: финальный вердикт
    INFO = "info"                 # информационное сообщение (логирование)


@dataclass
class Message:
    sender: str
    receiver: str
    msg_type: MessageType
    payload: dict[str, Any] = field(default_factory=dict)
    timestamp: str = field(default_factory=lambda: datetime.now().isoformat())

    def __repr__(self) -> str:
        return f"[{self.msg_type.value}] {self.sender} → {self.receiver}: {list(self.payload.keys())}"
