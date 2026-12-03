"""Independent local arbiter; replaces provider calls in the original."""
from core.base_agent import BaseAgent
from core.message import Message, MessageType
from tools.llm_client import analyze


class ArbiterAgent(BaseAgent):
    def __init__(self):
        super().__init__(name='Arbiter', role='Эмуляция независимого арбитра', weight=1.8)

    def can_handle(self, blackboard):
        return True

    def process(self, blackboard):
        result = analyze(blackboard.company_data)
        return Message(sender=self.name, receiver='orchestrator', msg_type=MessageType.RESPONSE,
                       payload={'verdict': result['verdict'], 'confidence': result['confidence'],
                                'reasons': [result['reasoning']], 'decision_path': 'emulation_arbiter'})

    def debate(self, opponent_message, blackboard):
        message = self.process(blackboard)
        message.msg_type = MessageType.REVISION
        message.payload['confidence'] = min(message.payload['confidence'], 0.65)
        message.payload['reasons'].append('Разногласия: уверенность ограничена; проверьте исходные данные.')
        return message
