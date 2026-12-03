"""
Веб-интерфейс мультиагентной системы FinTech-классификации.

Запуск:
    cd multiagent
    python web_app.py

Открыть: http://127.0.0.1:5055
"""
import io
import os
import sys
import tempfile
from pathlib import Path

from flask import Flask, jsonify, render_template, request, send_file

# Добавляем корень проекта в путь
_PROJECT_ROOT = Path(__file__).resolve().parent
if str(_PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(_PROJECT_ROOT))

app = Flask(__name__)
app.config["MAX_CONTENT_LENGTH"] = 6 * 1024 * 1024

MAX_FILE_SIZE = 5 * 1024 * 1024
MAX_ROWS = 50
ALLOWED_EXTS = {".xlsx", ".xls", ".csv", ".txt"}

MAGIC_BYTES = {
    ".xlsx": (b"\x50\x4B\x03\x04", "XLSX"),
    ".xls":  (b"\xD0\xCF\x11\xE0", "XLS"),
}


def _validate(file_storage):
    name = file_storage.filename or ""
    if not name:
        return False, "Файл не выбран"

    ext = Path(name).suffix.lower()
    if ext not in ALLOWED_EXTS:
        return False, f"Недопустимый формат «{ext or 'без расширения'}». Разрешены: {', '.join(sorted(ALLOWED_EXTS))}"

    data = file_storage.read()
    file_storage.seek(0)

    if len(data) == 0:
        return False, "Файл пустой"
    if len(data) > MAX_FILE_SIZE:
        mb = len(data) / 1024 / 1024
        return False, f"Файл слишком большой ({mb:.1f} МБ). Максимум 5 МБ"

    if ext in MAGIC_BYTES:
        sig, label = MAGIC_BYTES[ext]
        if data[:4] != sig:
            return False, f"Содержимое не соответствует расширению {ext.upper()} (ожидался {label}-формат)"

    if ext in (".csv", ".txt"):
        for enc in ("utf-8", "cp1251", "latin-1"):
            try:
                data.decode(enc)
                break
            except UnicodeDecodeError:
                continue
        else:
            return False, "Файл содержит нечитаемые символы"

    if ext in (".xlsx", ".xls", ".csv"):
        import pandas as pd
        try:
            if ext == ".xlsx":
                df = pd.read_excel(io.BytesIO(data), nrows=MAX_ROWS + 1)
            elif ext == ".xls":
                df = pd.read_excel(io.BytesIO(data), engine="xlrd", nrows=MAX_ROWS + 1)
            else:
                decoded = None
                for enc in ("utf-8", "cp1251"):
                    try:
                        decoded = data.decode(enc)
                        break
                    except UnicodeDecodeError:
                        continue
                if decoded is None:
                    return False, "Не удалось декодировать CSV"
                df = pd.read_csv(io.StringIO(decoded), sep=None, engine="python", nrows=MAX_ROWS + 1)

            if len(df) == 0:
                return False, "Файл не содержит строк с данными"
            if len(df) > MAX_ROWS:
                return False, f"Слишком много строк ({len(df)}). Максимум: {MAX_ROWS}"
        except Exception as exc:
            return False, f"Файл повреждён: {str(exc)[:150]}"

    return True, None


LLM_DISPLAY_NAMES = {
    "gigachat": "GigaChat",
    "claude": "Claude",
    "deepseek": "DeepSeek",
}


@app.route("/")
def index():
    from config.settings import LLM_PROVIDER
    llm_name = LLM_DISPLAY_NAMES.get(LLM_PROVIDER, LLM_PROVIDER)
    return render_template("index.html", llm_name=llm_name)


@app.route("/api/classify", methods=["POST"])
def classify():
    if "file" not in request.files:
        return jsonify({"ok": False, "error": "Файл не передан"}), 400

    f = request.files["file"]
    ok, err = _validate(f)
    if not ok:
        return jsonify({"ok": False, "error": err}), 422

    ext = Path(f.filename).suffix.lower()
    use_llm = request.form.get("use_llm", "true").lower() != "false"

    with tempfile.NamedTemporaryFile(suffix=ext, delete=False) as tmp:
        f.seek(0)
        tmp.write(f.read())
        tmp_path = tmp.name

    try:
        from main import classify_company, process_excel

        if ext == ".txt":
            raw = open(tmp_path, "rb").read()
            text = None
            for enc in ("utf-8", "cp1251"):
                try:
                    text = raw.decode(enc).strip()
                    break
                except UnicodeDecodeError:
                    continue
            if not text:
                return jsonify({"ok": False, "error": "Не удалось прочитать текстовый файл"}), 422
            result = classify_company(text, use_llm=use_llm)
            results = [result.get("result_json", result)]
        else:
            results = process_excel(tmp_path, use_llm=use_llm)

        return jsonify({"ok": True, "results": results, "count": len(results)})

    except Exception as exc:
        import traceback
        traceback.print_exc()  # логируем в консоль для отладки
        return jsonify({"ok": False, "error": "Произошла ошибка при обработке файла. Проверьте формат данных и попробуйте снова."}), 500
    finally:
        try:
            os.unlink(tmp_path)
        except OSError:
            pass


@app.route("/api/download", methods=["POST"])
def download():
    import pandas as pd
    from datetime import datetime

    body = request.get_json(silent=True)
    if not body or "results" not in body:
        return jsonify({"ok": False, "error": "Нет данных для выгрузки"}), 400

    results = body["results"]
    rows = []
    for r in results:
        info = r.get("company_info", {})
        voting = r.get("voting_details", {})
        voting_summary = "; ".join(
            f"{name}: {v['verdict']} ({round(v['confidence'] * 100)}%)"
            for name, v in voting.items()
        ) if voting else ""
        rows.append({
            "Название ПО": info.get("software_name") or "",
            "Компания": info.get("company_name") or "",
            "ИНН": info.get("inn") or "",
            "Сайт": info.get("website") or "",
            "Код продукта": info.get("okved") or "",
            "Класс ПО": info.get("software_class") or "",
            "Сегмент": r.get("segment", ""),
            "Уверенность, %": round((r.get("confidence", 0) or 0) * 100),
            "Риск": r.get("risk_level", ""),
            "Обоснование решения": r.get("justification") or "; ".join(r.get("reasons") or []),
            "Голосование агентов": voting_summary,
            "Рекомендуемые продукты": "; ".join(r.get("recommended_products") or []),
        })

    df = pd.DataFrame(rows)
    buf = io.BytesIO()
    with pd.ExcelWriter(buf, engine="openpyxl") as writer:
        df.to_excel(writer, index=False, sheet_name="Результаты")
        ws = writer.sheets["Результаты"]
        for col in ws.columns:
            max_len = max((len(str(c.value)) if c.value else 0) for c in col)
            ws.column_dimensions[col[0].column_letter].width = min(max_len + 3, 60)
    buf.seek(0)

    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    filename = f"multiagent_results_{timestamp}.xlsx"

    results_dir = Path(__file__).parent / "results"
    results_dir.mkdir(exist_ok=True)
    (results_dir / filename).write_bytes(buf.getvalue())
    buf.seek(0)

    return send_file(
        buf,
        mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        as_attachment=True,
        download_name=filename,
    )


@app.route("/api/feedback", methods=["POST"])
def feedback():
    """Принимает обратную связь: правильный вердикт для компании.

    Body JSON:
        {
            "voting_details": {"NameAnalyst": {"verdict": "FinTech"}, ...},
            "correct_verdict": "FinTech" | "Не FinTech"
        }
    """
    body = request.get_json(silent=True)
    if not body or "correct_verdict" not in body:
        return jsonify({"ok": False, "error": "Требуется correct_verdict"}), 400

    correct = body["correct_verdict"]
    if correct not in ("FinTech", "Не FinTech"):
        return jsonify({"ok": False, "error": "correct_verdict должен быть 'FinTech' или 'Не FinTech'"}), 400

    voting = body.get("voting_details", {})
    agent_verdicts = {name: v.get("verdict", "") for name, v in voting.items()}
    company_info = body.get("company_info", {})

    from main import get_weight_manager, get_company_memory
    wm = get_weight_manager()
    new_weights = wm.record_feedback(agent_verdicts, correct)

    # Обогащаем эталонные списки кодов при подтверждении FinTech
    mem = get_company_memory()
    mem.learn_from_feedback(
        okved=company_info.get("okved", ""),
        software_class=company_info.get("software_class", ""),
        correct_verdict=correct,
    )

    return jsonify({
        "ok": True,
        "new_weights": new_weights,
        "stats": wm.get_stats(),
        "reference": mem.get_reference_stats(),
    })


@app.route("/api/weights", methods=["GET"])
def weights():
    """Возвращает текущие веса и статистику агентов."""
    from main import get_weight_manager
    wm = get_weight_manager()
    return jsonify({
        "ok": True,
        "weights": wm.get_weights(),
        "stats": wm.get_stats(),
    })


@app.route("/api/memory", methods=["GET"])
def memory():
    """Возвращает накопленную память (Код продукта → FinTech %)."""
    from main import get_company_memory
    mem = get_company_memory()
    return jsonify({
        "ok": True,
        "okved_stats": mem.get_all_stats(),
        "reference": mem.get_reference_stats(),
    })


if __name__ == "__main__":
    app.run(debug=False, host="127.0.0.1", port=5055)
