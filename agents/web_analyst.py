"""Offline WebAnalyst: evaluates explicitly supplied site text, never crawls."""
from core.base_agent import BaseAgent
from core.message import Message, MessageType
from tools.llm_client import analyze


class WebAnalystAgent(BaseAgent):
    def __init__(self, **kwargs):
        super().__init__(name='WebAnalyst', role='Эмуляция предоставленного текста сайта', weight=2.0)

    def can_handle(self, blackboard):
        return True

    def process(self, blackboard):
        text = blackboard.company_data.get('site_text') or ''
        if not text:
            payload = {'abstain': True, 'reasons': ['Текст сайта не предоставлен. В эмуляции сайт не загружается.']}
        else:
            result = analyze({'site_text': text})
            payload = {'verdict': result['verdict'], 'confidence': result['confidence'],
                       'reasons': [result['reasoning'], 'Источник — загруженный пользователем текст, без обращения к сайту.'],
                       'criteria_details': {'site_available': None, 'simulated': True},
                       'decision_path': 'emulation_web'}
        return Message(sender=self.name, receiver='orchestrator', msg_type=MessageType.RESPONSE, payload=payload)
