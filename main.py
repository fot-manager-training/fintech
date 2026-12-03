"""
Мультиагентная система FinTech-классификации.

Использование:
    # Одиночная компания
    python -m multiagent.main --input "Тинькофф банк"

    # Excel-файл
    python -m multiagent.main --file "агент-claude/Тестовый файл.xlsx"

    # Без LLM (только rule-based агенты)
    python -m multiagent.main --input "Сбербанк" --no-llm

    # Подробный вывод
    python -m multiagent.main --input "Сбербанк" --verbose
"""
import argparse
import json
import sys
from pathlib import Path
from datetime import datetime

# Добавляем корень проекта в путь для импорта multiagent как пакета
_PROJECT_ROOT = Path(__file__).resolve().parent
if str(_PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(_PROJECT_ROOT))

from core.orchestrator import Orchestrator
from core.weight_manager import WeightManager
from core.memory import CompanyMemory
from agents.normalizer_agent import NormalizerAgent
from agents.name_analyst import NameAnalystAgent
from agents.web_analyst import WebAnalystAgent
from agents.registry_analyst import RegistryAnalystAgent
from agents.arbiter_agent import ArbiterAgent
from agents.consensus_agent import ConsensusAgent
from agents.formatter_agent import FormatterAgent

# Базовые веса агентов (до адаптации)
# Название и сайт — первичные признаки (описывают что компания реально делает)
# Код продукта — вторичный (бюрократический код, часто неточный)
BASE_WEIGHTS = {
    "NameAnalyst": 1.8,
    "WebAnalyst": 2.0,
    "RegistryAnalyst": 0.7,
    "Arbiter": 1.8,
}

# Singleton-экземпляры для persistence между запросами
_weight_manager = WeightManager(BASE_WEIGHTS)
_company_memory = CompanyMemory()


def get_weight_manager() -> WeightManager:
    return _weight_manager


def get_company_memory() -> CompanyMemory:
    return _company_memory


def build_orchestrator(use_llm: bool = True, verbose: bool = False) -> Orchestrator:
    """Собирает оркестратор со всеми агентами."""
    orch = Orchestrator(max_workers=4, verbose=verbose, memory=_company_memory)

    # Нормализатор
    orch.register_normalizer(NormalizerAgent())

    # Rule-based аналитики (работают параллельно)
    orch.register_analyst(NameAnalystAgent())
    orch.register_analyst(WebAnalystAgent())
    orch.register_analyst(RegistryAnalystAgent())

    # LLM-эксперт — вызывается только при конфликте или низкой уверенности
    if use_llm:
        orch.register_llm_analyst(ArbiterAgent())

    # Консенсус — с адаптивными весами
    weights = _weight_manager.get_weights()
    orch.register_consensus(ConsensusAgent(agent_weights=weights))

    # Форматтер
    orch.register_formatter(FormatterAgent())

    return orch


def classify_company(raw_input, use_llm: bool = True, verbose: bool = False) -> dict:
    """Классификация одной компании через мультиагентную систему."""
    orch = build_orchestrator(use_llm=use_llm, verbose=verbose)
    return orch.run(raw_input)


def process_excel(file_path: str, use_llm: bool = True, verbose: bool = False, workers: int = 4) -> list[dict]:
    """Пакетная обработка Excel-файла."""
    import pandas as pd
    from concurrent.futures import ThreadPoolExecutor, as_completed

    engine = "xlrd" if str(file_path).endswith(".xls") else "openpyxl"
    if str(file_path).lower().endswith('.csv'):
        try:
            df = pd.read_csv(file_path, sep=None, engine='python', encoding='utf-8-sig', dtype=str)
        except UnicodeDecodeError:
            df = pd.read_csv(file_path, sep=None, engine='python', encoding='cp1251', dtype=str)
    else:
        df = pd.read_excel(file_path, engine=engine, dtype=str)
    df = df.fillna('')
    if len(df) == 0 or len(df) > 50:
        raise ValueError('Ожидается от 1 до 50 строк с данными')
    rows = [(i, row.to_dict()) for i, row in df.iterrows()]

    results_map: dict[int, dict] = {}

    def _process(item):
        idx, row_dict = item
        if verbose:
            print(f"\n{'─' * 40}\nСтрока {idx}:")
        result = classify_company(row_dict, use_llm=use_llm, verbose=verbose)
        return idx, result.get("result_json", result)

    with ThreadPoolExecutor(max_workers=workers) as pool:
        futures = {pool.submit(_process, item): item[0] for item in rows}
        for future in as_completed(futures):
            idx, result = future.result()
            results_map[idx] = result

    return [results_map[i] for i, _ in rows]


def save_results_xlsx(results: list[dict], source_file: str) -> Path:
    """Сохраняет результаты в results/."""
    import pandas as pd

    results_dir = Path(__file__).parent / "results"
    results_dir.mkdir(exist_ok=True)

    source_stem = Path(source_file).stem
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    out_path = results_dir / f"{source_stem}_multiagent_{timestamp}.xlsx"

    rows = []
    for r in results:
        info = r.get("company_info", {})
        voting = r.get("voting_details", {})
        voting_summary = "; ".join(
            f"{name}: {v['verdict']} ({v['confidence']:.0%})"
            for name, v in voting.items()
        )
        rows.append({
            "Название ПО": info.get("software_name") or "",
            "Компания": info.get("company_name") or "",
            "ИНН": info.get("inn") or "",
            "Сайт": info.get("website") or "",
            "Код продукта": info.get("okved") or "",
            "Сегмент": r.get("segment", ""),
            "Уверенность, %": round(r.get("confidence", 0) * 100),
            "Риск": r.get("risk_level", ""),
            "Обоснование решения": r.get("justification") or "; ".join(r.get("reasons", [])),
            "Голосование агентов": voting_summary,
            "Рекомендуемые продукты": "; ".join(r.get("recommended_products", [])),
        })

    df = pd.DataFrame(rows)
    df.to_excel(out_path, index=False)
    return out_path


def main():
    parser = argparse.ArgumentParser(description="Мультиагентная FinTech-классификация")
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--input", type=str, help="Название компании или текст")
    group.add_argument("--file", type=str, help="Путь к Excel/CSV файлу")
    parser.add_argument("--verbose", action="store_true", help="Подробный вывод")
    parser.add_argument("--no-llm", action="store_true", help="Без LLM (только rule-based)")
    args = parser.parse_args()

    use_llm = not args.no_llm

    if args.input:
        result = classify_company(args.input, use_llm=use_llm, verbose=args.verbose)
        print(result.get("result_text", ""))
        print("\n--- JSON ---")
        print(json.dumps(result.get("result_json", result), ensure_ascii=False, indent=2))
    else:
        results = process_excel(args.file, use_llm=use_llm, verbose=args.verbose)
        out_path = save_results_xlsx(results, args.file)
        print(f"\nОбработано: {len(results)} компаний")
        print(f"Результат: {out_path}")


if __name__ == "__main__":
    main()
