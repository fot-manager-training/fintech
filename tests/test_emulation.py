import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from tools.llm_client import ask, analyze
from web_app import app
from main import classify_company


class EmulationTests(unittest.TestCase):
    def test_provider_is_always_local(self):
        from config.settings import LLM_PROVIDER
        self.assertEqual(LLM_PROVIDER, 'emulation')
        with patch('socket.create_connection', side_effect=AssertionError('Network forbidden')):
            result = json.loads(ask('Компания: Альфа\nОписание деятельности: Платёжный шлюз с API'))
        self.assertEqual(result['verdict'], 'FinTech')

    def test_prompt_examples_are_not_evidence(self):
        result = json.loads(ask('Компания: Альфа', system='Платёжный шлюз с API'))
        self.assertLess(result['confidence'], 0.6)

    def test_web_does_not_invent_site_content(self):
        from agents.web_analyst import WebAnalystAgent
        from core.blackboard import Blackboard
        board=Blackboard()
        board.company_data={'website':'http://127.0.0.1/secret'}
        with patch('socket.create_connection', side_effect=AssertionError('Network forbidden')):
            result=WebAnalystAgent().process(board)
        self.assertTrue(result.payload['abstain'])
        self.assertNotIn('site_unavailable', result.payload)

    def test_pipeline_runs_without_network(self):
        with patch('socket.create_connection', side_effect=AssertionError('Network forbidden')):
            result=classify_company({'Компания':'Пример Пэй','Название ПО':'Платёжный шлюз'})['result_json']
        self.assertIn(result['segment'], ('FinTech','Не FinTech','Требует проверки'))
        self.assertTrue(result['simulation'])
        self.assertTrue(0 <= result['confidence'] <= 1)

    def test_flask_upload_and_download(self):
        with app.test_client() as client:
            self.assertEqual(client.get('/').status_code, 200)
            self.assertEqual(client.get('/static/classifier-engine.js').status_code, 200)
            missing=client.post('/api/classify', data={})
            self.assertEqual(missing.status_code,400)
            with patch('socket.create_connection', side_effect=AssertionError('Network forbidden')):
                response=client.post('/api/classify',data={'file':(io.BytesIO('Платёжный шлюз'.encode()),'company.txt')})
            self.assertEqual(response.status_code,200)
            self.assertTrue(response.json['ok'])
            with tempfile.TemporaryDirectory() as output:
                # Avoid leaving exported files in the repository during CI.
                with patch('web_app.Path', return_value=Path(output)/'web_app.py'):
                    download=client.post('/api/download',json={'results':response.json['results']})
            self.assertEqual(download.status_code,200)
            self.assertTrue(download.data.startswith(b'PK'))

    def test_csv_processing_and_inn(self):
        from main import process_excel
        from agents.normalizer_agent import _parse_dict
        self.assertEqual(_parse_dict({'Компания':'Альфа','ИНН':'0012345678'})['inn'],'0012345678')
        with tempfile.TemporaryDirectory() as folder:
            file=Path(folder)/'companies.csv'
            file.write_text('Компания;Описание\nАльфа;Платёжный шлюз с API',encoding='utf-8-sig')
            result=process_excel(str(file))
        self.assertEqual(len(result),1)
        self.assertEqual(result[0]['company_info']['company_name'],'Альфа')


if __name__ == '__main__':
    unittest.main()
