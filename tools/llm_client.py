"""Deterministic local replacement for the original provider client. No network."""
import json
import re

STRONG = ('финтех', 'fintech', 'платежный шлюз', 'эквайр', 'процессинг',
          'скоринг', 'антифрод', 'kyc', 'aml', 'bnpl', 'необанк',
          'крипто', 'блокчейн', 'электронный кошел', 'цифровой банк')
FINANCE = ('банк', 'платеж', 'кредит', 'страхов', 'инвест', 'финансов')
TECH = ('программ', 'платформ', 'api', 'цифров', 'алгоритм', 'автоматизац')
OTHER = ('строитель', 'логистик', 'медицин', 'образован', 'ресторан', 'erp', 'бухгалтер')


def analyze(data: dict) -> dict:
    text = ' '.join(str(data.get(k) or '') for k in (
        'company_name', 'software_name', 'activity_text', 'site_text'
    )).lower().replace('ё', 'е')
    strong = [s for s in STRONG if s in text]
    positive = bool(strong) or (any(s in text for s in FINANCE) and any(s in text for s in TECH))
    incidental = 'принимаем оплат' in text or 'оплата карт' in text
    if positive and not (incidental and not strong):
        return {'verdict': 'FinTech', 'confidence': 0.78,
                'reasoning': 'Эмуляция: признаки финансового технологического продукта: ' + ', '.join(strong or ['финансовый и технологический контекст'])}
    if any(s in text for s in OTHER) or incidental:
        return {'verdict': 'Не FinTech', 'confidence': 0.82,
                'reasoning': 'Эмуляция: другая отрасль или обычный приём оплаты.'}
    return {'verdict': 'Не FinTech', 'confidence': 0.45,
            'reasoning': 'Эмуляция: данных о финансовом технологическом продукте недостаточно.'}


def ask(prompt: str, system: str = '') -> str:
    """Only labelled input data is evidence; system examples are excluded."""
    labels = {
        'company_name': ('Название компании', 'Компания', 'Компания-правообладатель'),
        'software_name': ('Название ПО/продукта', 'Название ПО'),
        'activity_text': ('Описание деятельности',),
        'site_text': ('Текст сайта',),
    }
    data = {}
    for key, names in labels.items():
        for label in names:
            found = re.search(r'^\s*-?\s*' + re.escape(label) + r':\s*([^\n]*)', prompt, re.M)
            if found:
                data[key] = found.group(1)
                break
    return json.dumps(analyze(data), ensure_ascii=False)
