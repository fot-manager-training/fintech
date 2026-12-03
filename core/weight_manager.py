"""
WeightManager — адаптивные веса агентов на основе обратной связи.

Хранит историю решений каждого агента (correct/total) и пересчитывает
веса пропорционально accuracy. Веса сохраняются в JSON-файле между запусками.

Формула:
    adaptive_weight = base_weight * (0.5 + accuracy)

    где accuracy = correct / total  (от 0 до 1)
    → при accuracy=0.5 (случайный) вес = base * 1.0 (без изменений)
    → при accuracy=1.0 (идеально)   вес = base * 1.5 (+50%)
    → при accuracy=0.0 (всегда ошибается) вес = base * 0.5 (-50%)

Минимум 10 наблюдений для начала адаптации (до этого — base_weight).
"""
import json
from pathlib import Path
from threading import Lock

DEFAULT_DATA_PATH = Path(__file__).resolve().parent.parent / "data" / "agent_weights.json"
MIN_OBSERVATIONS = 10  # минимум наблюдений для адаптации


class WeightManager:
    def __init__(self, base_weights: dict[str, float], data_path: Path | None = None):
        self.base_weights = dict(base_weights)
        self.data_path = data_path or DEFAULT_DATA_PATH
        self._lock = Lock()
        self._stats: dict[str, dict] = {}  # {agent_name: {correct: int, total: int}}
        self._load()

    def _load(self) -> None:
        if self.data_path.exists():
            try:
                raw = json.loads(self.data_path.read_text(encoding="utf-8"))
                self._stats = raw.get("agent_stats", {})
            except (json.JSONDecodeError, KeyError):
                self._stats = {}

    def _save(self) -> None:
        self.data_path.parent.mkdir(parents=True, exist_ok=True)
        data = {
            "agent_stats": self._stats,
            "adaptive_weights": self.get_weights(),
        }
        self.data_path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")

    def get_weights(self) -> dict[str, float]:
        """Возвращает текущие адаптивные веса."""
        weights = {}
        for agent, base in self.base_weights.items():
            stats = self._stats.get(agent, {})
            total = stats.get("total", 0)
            if total >= MIN_OBSERVATIONS:
                accuracy = stats["correct"] / total
                weights[agent] = round(base * (0.5 + accuracy), 3)
            else:
                weights[agent] = base
        return weights

    def get_stats(self) -> dict[str, dict]:
        """Возвращает статистику для отображения на фронте."""
        result = {}
        for agent, base in self.base_weights.items():
            stats = self._stats.get(agent, {"correct": 0, "total": 0})
            total = stats.get("total", 0)
            correct = stats.get("correct", 0)
            accuracy = correct / total if total > 0 else None
            adaptive = self.get_weights().get(agent, base)
            result[agent] = {
                "base_weight": base,
                "adaptive_weight": adaptive,
                "accuracy": round(accuracy, 3) if accuracy is not None else None,
                "correct": correct,
                "total": total,
                "adapted": total >= MIN_OBSERVATIONS,
            }
        return result

    def record_feedback(self, agent_verdicts: dict[str, str], correct_verdict: str) -> dict[str, float]:
        """Записывает обратную связь: для каждого агента — совпал ли его вердикт с правильным.

        Args:
            agent_verdicts: {agent_name: verdict} — вердикт каждого агента
            correct_verdict: правильный вердикт ("FinTech" или "Не FinTech")

        Returns:
            Обновлённые адаптивные веса
        """
        with self._lock:
            for agent_name, agent_verdict in agent_verdicts.items():
                if agent_name not in self.base_weights:
                    continue
                if agent_name not in self._stats:
                    self._stats[agent_name] = {"correct": 0, "total": 0}
                self._stats[agent_name]["total"] += 1
                if agent_verdict == correct_verdict:
                    self._stats[agent_name]["correct"] += 1
            self._save()
        return self.get_weights()

    def reset(self) -> None:
        """Сброс статистики."""
        with self._lock:
            self._stats = {}
            self._save()
