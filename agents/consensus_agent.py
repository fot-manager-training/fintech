"""
ConsensusAgent — агрегирует мнения всех аналитиков и выносит финальный вердикт.

Логика:
1. Взвешенное голосование: каждый голос = confidence × weight агента
2. Если разница между "за" и "против" мала → запрос дебатов
3. После дебатов — повторное голосование
"""
from core.base_agent import BaseAgent
from core.blackboard import Blackboard
from core.message import Message, MessageType


DEBATE_THRESHOLD = 0.15  # если разрыв меньше — нужны дебаты


class ConsensusAgent(BaseAgent):
    def __init__(self, agent_weights: dict[str, float] | None = None):
        super().__init__(
            name="Consensus",
            role="Агрегирует мнения аналитиков через взвешенное голосование",
            weight=0,  # не участвует в голосовании сам
        )
        self.agent_weights = agent_weights or {}

    def can_handle(self, blackboard: Blackboard) -> bool:
        return len(blackboard.verdicts) > 0

    def process(self, blackboard: Blackboard) -> Message:
        verdicts = blackboard.get_all_verdicts()

        if not verdicts:
            return Message(
                sender=self.name,
                receiver="orchestrator",
                msg_type=MessageType.CONSENSUS,
                payload={
                    "verdict": "Не FinTech",
                    "confidence": 0.50,
                    "reasons": ["Все агенты воздержались — недостаточно данных для классификации"],
                    "decision_path": "consensus_empty",
                    "voting_details": {},
                },
            )

        # Взвешенное голосование (только по реальным голосам, без abstain)
        fintech_score = 0.0
        not_fintech_score = 0.0
        fintech_conf_sum = 0.0
        fintech_weight_sum = 0.0
        not_fintech_conf_sum = 0.0
        not_fintech_weight_sum = 0.0
        all_reasons = []
        voting_details = {}

        for agent_name, v in verdicts.items():
            weight = self.agent_weights.get(agent_name, 1.0)
            conf = v.get("confidence", 0.5)
            weighted = conf * weight
            verdict = v.get("verdict", "Не FinTech")

            voting_details[agent_name] = {
                "verdict": verdict,
                "confidence": conf,
                "weight": weight,
                "weighted_score": round(weighted, 3),
                "criteria_details": v.get("criteria_details", {}),
            }

            if verdict == "FinTech":
                fintech_score += weighted
                fintech_conf_sum += conf * weight
                fintech_weight_sum += weight
            else:
                not_fintech_score += weighted
                not_fintech_conf_sum += conf * weight
                not_fintech_weight_sum += weight

            for r in v.get("reasons", []):
                all_reasons.append(f"[{agent_name}] {r}")

        total = fintech_score + not_fintech_score
        if total == 0:
            fintech_ratio = 0.5
        else:
            fintech_ratio = fintech_score / total

        gap = abs(fintech_ratio - 0.5) * 2  # 0..1, где 1 = полное единогласие

        # Определяем, нужны ли дебаты
        fintech_names, not_fintech_names = blackboard.get_conflicting_verdicts()
        has_conflict = len(fintech_names) > 0 and len(not_fintech_names) > 0
        needs_debate = has_conflict and gap < DEBATE_THRESHOLD

        # Проверяем, были ли уже дебаты (чтобы не зацикливаться)
        debate_already_happened = any(
            m.msg_type == MessageType.REVISION for m in blackboard.messages
        )
        if debate_already_happened:
            needs_debate = False

        # Confidence = средневзвешенная уверенность победившей стороны
        if fintech_ratio >= 0.5:
            verdict = "FinTech"
            if fintech_weight_sum > 0:
                confidence = round(fintech_conf_sum / fintech_weight_sum, 2)
            else:
                confidence = 0.50
        else:
            verdict = "Не FinTech"
            if not_fintech_weight_sum > 0:
                confidence = round(not_fintech_conf_sum / not_fintech_weight_sum, 2)
            else:
                confidence = 0.50

        return Message(
            sender=self.name,
            receiver="orchestrator",
            msg_type=MessageType.CONSENSUS,
            payload={
                "verdict": verdict,
                "confidence": confidence,
                "reasons": all_reasons,
                "decision_path": "consensus_vote",
                "needs_debate": needs_debate,
                "voting_details": voting_details,
                "fintech_score": round(fintech_score, 3),
                "not_fintech_score": round(not_fintech_score, 3),
                "gap": round(gap, 3),
            },
        )
