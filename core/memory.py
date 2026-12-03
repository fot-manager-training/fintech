"""
CompanyMemory — память между компаниями.

Два механизма:
1. Статистика кодов продукта → % FinTech (корректировка confidence)
2. Эталонные коды (reference_codes.json) + обогащение через feedback
"""
import json
import re
from pathlib import Path
from threading import Lock

DEFAULT_DATA_PATH = Path(__file__).resolve().parent.parent / "data" / "okved_memory.json"
REFERENCE_PATH = Path(__file__).resolve().parent.parent / "data" / "reference_codes.json"
MIN_OBSERVATIONS = 5
MEMORY_INFLUENCE = 0.08


class CompanyMemory:
    def __init__(self, data_path: Path | None = None):
        self.data_path = data_path or DEFAULT_DATA_PATH
        self._lock = Lock()
        self._okved_stats: dict[str, dict] = {}
        self._reference: dict = {}
        self._load()
        self._load_reference()

    def _load(self) -> None:
        if self.data_path.exists():
            try:
                raw = json.loads(self.data_path.read_text(encoding="utf-8"))
                self._okved_stats = raw.get("okved_stats", {})
            except (json.JSONDecodeError, KeyError):
                self._okved_stats = {}

    def _load_reference(self) -> None:
        if REFERENCE_PATH.exists():
            try:
                self._reference = json.loads(REFERENCE_PATH.read_text(encoding="utf-8"))
            except (json.JSONDecodeError, KeyError):
                self._reference = {}

    def _save(self) -> None:
        self.data_path.parent.mkdir(parents=True, exist_ok=True)
        data = {"okved_stats": self._okved_stats}
        self.data_path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")

    def _save_reference(self) -> None:
        REFERENCE_PATH.parent.mkdir(parents=True, exist_ok=True)
        REFERENCE_PATH.write_text(
            json.dumps(self._reference, ensure_ascii=False, indent=2), encoding="utf-8"
        )

    # --- Эталонные коды ---

    def get_known_fintech_okveds(self) -> dict[str, str]:
        """Все известные финтех-коды продукта (эталонные + выученные)."""
        result = {}
        result.update(self._reference.get("fintech_okved", {}))
        result.update(self._reference.get("learned_okved", {}))
        return result

    def get_known_fintech_classes(self) -> dict[str, str]:
        """Все известные финтех-классы ПО (эталонные + выученные)."""
        result = {}
        result.update(self._reference.get("fintech_class_po", {}))
        result.update(self._reference.get("learned_class_po", {}))
        return result

    def is_known_fintech_okved(self, okved: str) -> bool:
        """Проверяет, есть ли код в эталонных/выученных списках."""
        if not okved:
            return False
        clean = okved.strip()[:5]
        known = self.get_known_fintech_okveds()
        return clean in known or any(clean.startswith(k) for k in known)

    def is_known_fintech_class(self, software_class: str) -> str | None:
        """Проверяет класс ПО по эталонному/выученному списку.
        Возвращает код совпавшего класса или None."""
        if not software_class:
            return None
        codes = re.findall(r'(\d{1,2}\.\d{2})', software_class)
        known = self.get_known_fintech_classes()
        for code in codes:
            if code in known:
                return code
        return None

    def learn_from_feedback(self, okved: str, software_class: str,
                            correct_verdict: str) -> None:
        """Обогащает эталонные списки при подтверждении FinTech."""
        if correct_verdict != "FinTech":
            return

        changed = False

        if okved:
            clean = okved.strip()[:5]
            learned = self._reference.setdefault("learned_okved", {})
            if clean and clean not in learned:
                # Не добавляем если уже в эталонных
                ref = self._reference.get("fintech_okved", {})
                if clean not in ref:
                    learned[clean] = "выучен из feedback"
                    changed = True

        if software_class:
            codes = re.findall(r'(\d{1,2}\.\d{2})', software_class)
            learned_cls = self._reference.setdefault("learned_class_po", {})
            ref_cls = self._reference.get("fintech_class_po", {})
            for code in codes:
                if code not in learned_cls and code not in ref_cls:
                    learned_cls[code] = f"выучен из feedback ({software_class[:60]})"
                    changed = True

        if changed:
            with self._lock:
                self._save_reference()

    def get_reference_stats(self) -> dict:
        """Статистика эталонных кодов для UI."""
        return {
            "fintech_okved": self._reference.get("fintech_okved", {}),
            "fintech_class_po": self._reference.get("fintech_class_po", {}),
            "learned_okved": self._reference.get("learned_okved", {}),
            "learned_class_po": self._reference.get("learned_class_po", {}),
        }

    # --- Статистика по кодам (prior) ---

    def record(self, okved: str, verdict: str) -> None:
        if not okved or not okved.strip():
            return
        okved = okved.strip()
        with self._lock:
            if okved not in self._okved_stats:
                self._okved_stats[okved] = {"fintech": 0, "total": 0}
            self._okved_stats[okved]["total"] += 1
            if verdict == "FinTech":
                self._okved_stats[okved]["fintech"] += 1
            self._save()

    def get_prior(self, okved: str) -> dict | None:
        if not okved or not okved.strip():
            return None
        okved = okved.strip()
        stats = self._okved_stats.get(okved)
        if not stats or stats["total"] < MIN_OBSERVATIONS:
            return None
        ratio = stats["fintech"] / stats["total"]
        shift = (ratio - 0.5) * 2 * MEMORY_INFLUENCE
        return {
            "fintech_ratio": round(ratio, 3),
            "total": stats["total"],
            "confidence_shift": round(shift, 4),
        }

    def adjust_confidence(self, okved: str, verdict: str, confidence: float) -> tuple[float, str | None]:
        prior = self.get_prior(okved)
        if not prior:
            return confidence, None

        shift = prior["confidence_shift"]
        if verdict == "FinTech":
            adjusted = confidence + shift
        else:
            adjusted = confidence - shift

        adjusted = round(max(0.10, min(0.99, adjusted)), 2)
        if adjusted == confidence:
            return confidence, None

        direction = "+" if adjusted > confidence else ""
        reason = (
            f"Память: Код продукта {okved} встречался {prior['total']} раз "
            f"(FinTech в {prior['fintech_ratio']:.0%} случаев) "
            f"→ confidence {direction}{(adjusted - confidence):.0%}"
        )
        return adjusted, reason

    def get_all_stats(self) -> dict[str, dict]:
        result = {}
        for okved, stats in self._okved_stats.items():
            total = stats["total"]
            fintech = stats["fintech"]
            result[okved] = {
                "fintech": fintech,
                "not_fintech": total - fintech,
                "total": total,
                "fintech_ratio": round(fintech / total, 3) if total > 0 else 0,
                "active": total >= MIN_OBSERVATIONS,
            }
        return result

    def reset(self) -> None:
        with self._lock:
            self._okved_stats = {}
            self._save()
