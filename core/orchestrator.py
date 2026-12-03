"""
Orchestrator — центральный координатор мультиагентной системы.

Логика:
1. Получает данные о компании → создаёт Blackboard
2. Запускает NormalizerAgent
3. Параллельно запускает всех аналитических агентов (can_handle → process)
4. Передаёт результаты ConsensusAgent
5. Если есть конфликт — запускает раунд дебатов
6. Возвращает финальный результат
"""
from concurrent.futures import ThreadPoolExecutor, as_completed

from .base_agent import BaseAgent
from .blackboard import Blackboard
from .memory import CompanyMemory
from .message import Message, MessageType


EARLY_EXIT_CONFIDENCE = 0.92   # порог для раннего выхода без консенсуса
LLM_TRIGGER_CONFIDENCE = 0.80  # вызывать LLM если max confidence ниже этого
SITE_UNAVAILABLE_PENALTY = 0.10  # штраф к confidence, если сайт недоступен


class Orchestrator:
    def __init__(self, max_workers: int = 4, verbose: bool = False,
                 memory: CompanyMemory | None = None):
        self.rule_analysts: list[BaseAgent] = []
        self.llm_analyst: BaseAgent | None = None
        self.normalizer: BaseAgent | None = None
        self.consensus: BaseAgent | None = None
        self.formatter: BaseAgent | None = None
        self.max_workers = max_workers
        self.verbose = verbose
        self.memory = memory or CompanyMemory()

    def register_normalizer(self, agent: BaseAgent) -> None:
        self.normalizer = agent

    def register_analyst(self, agent: BaseAgent) -> None:
        self.rule_analysts.append(agent)

    def register_llm_analyst(self, agent: BaseAgent) -> None:
        self.llm_analyst = agent

    def register_consensus(self, agent: BaseAgent) -> None:
        self.consensus = agent

    def register_formatter(self, agent: BaseAgent) -> None:
        self.formatter = agent

    def _log(self, text: str) -> None:
        if self.verbose:
            print(f"  [Orchestrator] {text}")

    def run(self, raw_input) -> dict:
        """Запустить полный цикл классификации одной компании."""
        board = Blackboard()
        board._memory = self.memory  # для доступа из агентов

        # --- Шаг 1: Нормализация ---
        self._log("Шаг 1: Нормализация")
        if self.normalizer:
            msg = self.normalizer.process(board, raw_input=raw_input)
            board.add_message(msg)
            board.company_data = msg.payload
        else:
            board.company_data = raw_input if isinstance(raw_input, dict) else {"company_name": str(raw_input)}

        self._log(f"  Данные: {board.company_data.get('company_name', '?')}")

        # --- Шаг 2: Параллельный запуск rule-based аналитиков ---
        self._log("Шаг 2: Rule-based анализ")
        eligible = [a for a in self.rule_analysts if a.can_handle(board)]
        self._log(f"  Активные агенты: {[a.name for a in eligible]}")

        self._run_analysts(eligible, board)

        # --- Шаг 2.5: Early exit при высокой уверенности ---
        early = self._check_early_exit(board)
        if early:
            self._log(f"  ⚡ Early exit: {early.get('verdict')} "
                      f"(conf={early.get('confidence')})")
            board.final_result = early
            return self._format_and_return(board)

        # --- Шаг 3: LLM только при конфликте или низкой уверенности ---
        if self.llm_analyst and self._needs_llm(board):
            self._log("Шаг 3: LLM-эксперт (конфликт/низкая уверенность)")
            self._run_analysts([self.llm_analyst], board)
        else:
            self._log("Шаг 3: LLM не нужен — rule-based агенты уверены")

        # --- Шаг 4: Консенсус ---
        self._log("Шаг 4: Консенсус")
        if self.consensus:
            consensus_msg = self.consensus.process(board)
            board.add_message(consensus_msg)
            board.final_result = consensus_msg.payload

            # --- Шаг 4.5: Дебаты при конфликте ---
            if consensus_msg.payload.get("needs_debate"):
                self._log("Шаг 4.5: Дебаты (агенты не согласны)")
                board = self._run_debate(board)
                # После дебатов оркестратор сам принимает решение,
                # взвешивая обновлённые вердикты (без повторного ConsensusAgent)
                board.final_result = self._orchestrator_decision(board, consensus_msg.payload)
        else:
            if board.verdicts:
                best = max(board.verdicts.values(), key=lambda v: v.get("confidence", 0))
                board.final_result = best
            else:
                board.final_result = {
                    "verdict": "Не FinTech", "confidence": 0.0,
                    "reasons": ["Ни один агент не предоставил результат"],
                }

        # --- Штраф за недоступный сайт ---
        self._apply_site_penalty(board)

        # --- Корректировка по памяти (Код продукта prior) ---
        self._apply_memory_prior(board)

        self._log(f"  Результат: {board.final_result.get('verdict')} "
                  f"(conf={board.final_result.get('confidence')})")

        # --- Запись в память ---
        self._record_to_memory(board)

        return self._format_and_return(board)

    def _run_analysts(self, agents: list[BaseAgent], board: Blackboard) -> None:
        """Параллельно запускает агентов, записывает только не-abstain вердикты."""
        def _run_agent(agent: BaseAgent) -> tuple[BaseAgent, Message]:
            return agent, agent.process(board)

        with ThreadPoolExecutor(max_workers=self.max_workers) as pool:
            futures = {pool.submit(_run_agent, a): a for a in agents}
            for future in as_completed(futures):
                agent = futures[future]
                try:
                    agent, msg = future.result()
                    board.add_message(msg)
                    if msg.payload.get("abstain"):
                        self._log(f"  {agent.name}: воздержался — "
                                  f"{msg.payload.get('reasons', [''])[0]}")
                        board.abstained[agent.name] = msg.payload
                    else:
                        board.set_verdict(agent.name, msg.payload)
                        self._log(f"  {agent.name}: {msg.payload.get('verdict')} "
                                  f"(conf={msg.payload.get('confidence')})")
                except Exception as e:
                    self._log(f"  {agent.name}: ОШИБКА — {e}")

    def _check_early_exit(self, board: Blackboard) -> dict | None:
        """Если есть один уверенный вердикт ≥ порога — вернуть его сразу."""
        if len({v.get("verdict") for v in board.verdicts.values()}) > 1:
            return None
        for name, v in board.verdicts.items():
            if v.get("confidence", 0) >= EARLY_EXIT_CONFIDENCE:
                return v
        return None

    def _needs_llm(self, board: Blackboard) -> bool:
        """LLM нужен если: есть конфликт, или все воздержались, или max confidence низкий."""
        if not board.verdicts:
            return True  # все воздержались
        verdicts_list = list(board.verdicts.values())
        unique_verdicts = {v.get("verdict") for v in verdicts_list}
        if len(unique_verdicts) > 1:
            return True  # конфликт
        max_conf = max(v.get("confidence", 0) for v in verdicts_list)
        return max_conf < LLM_TRIGGER_CONFIDENCE

    def _orchestrator_decision(self, board: Blackboard, pre_debate: dict) -> dict:
        """Оркестратор принимает финальное решение после дебатов.

        Вместо повторного запуска ConsensusAgent, оркестратор анализирует:
        1. Обновлённые вердикты агентов после дебатов
        2. Кто изменил мнение (это усиливает позицию другой стороны)
        3. Веса агентов из ConsensusAgent
        """
        weights = self.consensus.agent_weights if self.consensus else {}
        verdicts = board.get_all_verdicts()

        if not verdicts:
            return pre_debate  # fallback на до-дебатный результат

        # Взвешенное голосование по обновлённым вердиктам
        fintech_score = 0.0
        not_fintech_score = 0.0
        fintech_confs = []
        not_fintech_confs = []
        all_reasons = []
        voting_details = {}

        for agent_name, v in verdicts.items():
            weight = weights.get(agent_name, 1.0)
            conf = v.get("confidence", 0.5)
            verdict = v.get("verdict", "Не FinTech")
            weighted = conf * weight

            voting_details[agent_name] = {
                "verdict": verdict,
                "confidence": conf,
                "weight": weight,
                "weighted_score": round(weighted, 3),
                "criteria_details": v.get("criteria_details", {}),
            }

            if verdict == "FinTech":
                fintech_score += weighted
                fintech_confs.append((conf, weight))
            else:
                not_fintech_score += weighted
                not_fintech_confs.append((conf, weight))

            for r in v.get("reasons", []):
                all_reasons.append(f"[{agent_name}] {r}")

        # Определяем победителя
        if fintech_score >= not_fintech_score:
            verdict = "FinTech"
            winner_confs = fintech_confs
        else:
            verdict = "Не FinTech"
            winner_confs = not_fintech_confs

        # Confidence = средневзвешенная уверенность победившей стороны
        if winner_confs:
            total_weight = sum(w for _, w in winner_confs)
            confidence = round(sum(c * w for c, w in winner_confs) / total_weight, 2)
        else:
            confidence = 0.50

        total = fintech_score + not_fintech_score
        gap = abs(fintech_score - not_fintech_score) / total if total > 0 else 0

        self._log(f"  Оркестратор после дебатов: {verdict} "
                  f"(conf={confidence}, gap={gap:.3f})")

        return {
            "verdict": verdict,
            "confidence": confidence,
            "reasons": all_reasons,
            "decision_path": "orchestrator_post_debate",
            "voting_details": voting_details,
            "fintech_score": round(fintech_score, 3),
            "not_fintech_score": round(not_fintech_score, 3),
            "gap": round(gap, 3),
        }

    def _apply_site_penalty(self, board: Blackboard) -> None:
        """Если сайт недоступен — снижаем confidence (не abstain, а штраф).
        Недоступный сайт ≠ «не финтех», но означает неполноту данных."""
        web_abstain = board.abstained.get("WebAnalyst", {})
        if web_abstain.get("site_unavailable"):
            result = board.final_result
            if result:
                old_conf = result.get("confidence", 0.5)
                new_conf = round(max(old_conf - SITE_UNAVAILABLE_PENALTY, 0.10), 2)
                result["confidence"] = new_conf
                result.setdefault("reasons", []).append(
                    f"Сайт недоступен — уверенность снижена на {SITE_UNAVAILABLE_PENALTY:.0%} "
                    f"(было {old_conf:.0%} → стало {new_conf:.0%})"
                )
                self._log(f"  Штраф за недоступный сайт: {old_conf:.0%} → {new_conf:.0%}")

    def _apply_memory_prior(self, board: Blackboard) -> None:
        """Корректирует confidence на основе накопленного опыта по Код продукта."""
        result = board.final_result
        if not result:
            return
        okved = board.company_data.get("okved", "")
        if not okved:
            return
        verdict = result.get("verdict", "")
        confidence = result.get("confidence", 0.5)
        adjusted, reason = self.memory.adjust_confidence(okved, verdict, confidence)
        if reason:
            result["confidence"] = adjusted
            result.setdefault("reasons", []).append(reason)
            result["memory_applied"] = True
            self._log(f"  Память: {confidence:.0%} → {adjusted:.0%} ({reason})")

    def _record_to_memory(self, board: Blackboard) -> None:
        """Записывает результат классификации в память для будущих решений."""
        result = board.final_result
        if not result:
            return
        okved = board.company_data.get("okved", "")
        verdict = result.get("verdict", "")
        if okved and verdict:
            self.memory.record(okved, verdict)

    def _format_and_return(self, board: Blackboard) -> dict:
        """Форматирование финального результата."""
        if self.formatter:
            fmt_msg = self.formatter.process(board)
            board.add_message(fmt_msg)
            return fmt_msg.payload
        return board.final_result

    def _run_debate(self, board: Blackboard, max_rounds: int = 2) -> Blackboard:
        """Многораундовые дебаты: агенты обмениваются аргументами до стабилизации.

        Раунды продолжаются (до max_rounds), пока:
        - есть конфликт (разные вердикты)
        - хотя бы один агент изменил confidence на ≥5% в прошлом раунде
        """
        all_agents = list(self.rule_analysts)
        if self.llm_analyst:
            all_agents.append(self.llm_analyst)
        agent_map = {a.name: a for a in all_agents}

        for round_num in range(1, max_rounds + 1):
            fintech_names, not_fintech_names = board.get_conflicting_verdicts()

            if not fintech_names or not not_fintech_names:
                self._log(f"  Раунд {round_num}: конфликт исчерпан, дебаты завершены")
                break

            self._log(f"  Раунд {round_num}: FinTech={fintech_names} vs Не FinTech={not_fintech_names}")

            # Собираем аргументы каждой стороны
            fintech_args = []
            for name in fintech_names:
                v = board.get_verdict(name)
                if v:
                    fintech_args.extend(v.get("reasons", []))

            not_fintech_args = []
            for name in not_fintech_names:
                v = board.get_verdict(name)
                if v:
                    not_fintech_args.extend(v.get("reasons", []))

            # Запоминаем confidence до раунда для проверки стабилизации
            conf_before = {
                name: board.get_verdict(name).get("confidence", 0)
                for name in fintech_names + not_fintech_names
                if board.get_verdict(name)
            }

            # Отправляем контр-аргументы
            for name in fintech_names:
                agent = agent_map.get(name)
                if agent:
                    debate_msg = Message(
                        sender="orchestrator",
                        receiver=name,
                        msg_type=MessageType.DEBATE,
                        payload={"counter_arguments": not_fintech_args, "side": "Не FinTech"},
                    )
                    revision = agent.debate(debate_msg, board)
                    board.add_message(revision)
                    if revision.payload.get("verdict"):
                        old_conf = conf_before.get(name, 0)
                        new_conf = revision.payload.get("confidence", 0)
                        board.set_verdict(name, revision.payload)
                        self._log(f"    {name}: {revision.payload.get('verdict')} "
                                  f"conf {old_conf:.0%} → {new_conf:.0%}")

            for name in not_fintech_names:
                agent = agent_map.get(name)
                if agent:
                    debate_msg = Message(
                        sender="orchestrator",
                        receiver=name,
                        msg_type=MessageType.DEBATE,
                        payload={"counter_arguments": fintech_args, "side": "FinTech"},
                    )
                    revision = agent.debate(debate_msg, board)
                    board.add_message(revision)
                    if revision.payload.get("verdict"):
                        old_conf = conf_before.get(name, 0)
                        new_conf = revision.payload.get("confidence", 0)
                        board.set_verdict(name, revision.payload)
                        self._log(f"    {name}: {revision.payload.get('verdict')} "
                                  f"conf {old_conf:.0%} → {new_conf:.0%}")

            # Проверяем стабилизацию: если ни один агент не сдвинулся на ≥5%, стоп
            max_shift = 0
            for name, old_c in conf_before.items():
                new_v = board.get_verdict(name)
                if new_v:
                    max_shift = max(max_shift, abs(new_v.get("confidence", 0) - old_c))
            if max_shift < 0.05:
                self._log(f"  Раунд {round_num}: стабилизация (макс. сдвиг {max_shift:.0%}), стоп")
                break

        return board
