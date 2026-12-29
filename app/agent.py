import os
import time
from dotenv import load_dotenv
from google import genai
from google.genai import types
from sqlalchemy.orm import Session

from app import models
from app.tools import build_coach_context, create_agent_tools

load_dotenv(override=True)

DEFAULT_GEMINI_MODEL = "gemini-3.5-flash-lite"
MAX_HISTORY_MESSAGES = 12
MAX_TOOL_STEPS = 5
MAX_RETRIES_PER_MODEL = 3
RETRY_DELAYS_SEC = (1.5, 3.0)
RETRYABLE_STATUS_CODES = {429, 500, 502, 503, 504}
MUTATING_TOOLS = {"log_daily_item", "update_workout_plan"}


class TransientAIError(RuntimeError):
    """Gemini API vaqtincha band yoki javob bermayotgan holat."""


def _get_client() -> genai.Client:
    api_key = os.getenv("GEMINI_API_KEY", "").strip()
    if not api_key or api_key == "keyinroq_kiritamiz":
        raise ValueError("GEMINI_API_KEY to'g'ri kiritilmagan. .env faylini tekshiring.")
    return genai.Client(api_key=api_key)


def _get_model_candidates() -> list[str]:
    primary = os.getenv("GEMINI_MODEL", DEFAULT_GEMINI_MODEL).strip()
    raw_fallbacks = os.getenv("GEMINI_FALLBACK_MODELS", "")
    fallbacks = [m.strip() for m in raw_fallbacks.split(",") if m.strip()]
    return list(dict.fromkeys(m for m in (primary, *fallbacks) if m))


def _is_retryable_error(exc: Exception) -> bool:
    code = getattr(exc, "code", None) or getattr(exc, "status_code", None)
    if isinstance(code, int) and code in RETRYABLE_STATUS_CODES:
        return True
    text = str(exc).upper()
    return any(
        token in text
        for token in (
            "503",
            "UNAVAILABLE",
            "429",
            "RESOURCE_EXHAUSTED",
            "DEADLINE_EXCEEDED",
            "OVERLOADED",
        )
    )


def _generate_with_retry(
    client: genai.Client,
    contents,
    config: types.GenerateContentConfig,
):
    last_exc = None
    for model_name in _get_model_candidates():
        for attempt in range(MAX_RETRIES_PER_MODEL):
            try:
                return client.models.generate_content(
                    model=model_name,
                    contents=contents,
                    config=config,
                )
            except Exception as exc:
                last_exc = exc
                if not _is_retryable_error(exc):
                    raise
                if attempt < MAX_RETRIES_PER_MODEL - 1:
                    delay = RETRY_DELAYS_SEC[min(attempt, len(RETRY_DELAYS_SEC) - 1)]
                    time.sleep(delay)

    raise TransientAIError(
        "Gemini serveri hozir vaqtincha band (503). Bir daqiqadan keyin qayta urinib ko'ring."
    ) from last_exc


def _build_system_instruction(db: Session) -> str:
    try:
        live_snapshot = build_coach_context(db, days=7)
    except Exception:
        db.rollback()
        live_snapshot = "Jonli snapshot vaqtincha yuklanmadi — kerakli ma'lumot uchun tool'larni chaqir."

    return (
        "Sen DayFlow ilovasining shaxsiy intizom, kun tartibi va mashg'ulotlar bo'yicha AI murabbiyisan.\n\n"
        "=== JONLI MA'LUMOTLAR (NEON DB) ===\n"
        f"{live_snapshot}\n"
        "===================================\n\n"
        "Qoidalar:\n"
        "1. Har doim o'zbek tilida, to'g'ridan-to'g'ri, lo'nda va amaliy javob ber. "
        "Bo'sh maqtov ('barakalla!', 'ajoyib!') va umumiy motivatsion gaplarni yozma.\n"
        "2. Oxirgi N kunlik tahlilda quyidagilarni aniq ajratib ko'rsat:\n"
        "   - nechta kunda yozuv bor va nechtasida yozuv yo'q (bo'sh kunlarni 'yutqazilgan' deb taxmin qilma);\n"
        "   - faqat yozuv bor kunlar bo'yicha intizom foizi (buni barcha N kun foizi bilan aralashtirma!);\n"
        "   - kunma-kun qisqa holat (to'liq / qisman / yozuv yo'q);\n"
        "   - yozuv bor kunlar kesimida qolib ketgan odatlar va bugun hali bajarilmagan punktlar.\n"
        "3. Foydalanuvchi 7 kundan uzoqroq davrni (masalan, 30 kunlik) so'rasa, albatta get_stats_summary(days=...) tool'ini chaqir.\n"
        "4. Foydalanuvchi biror odatni bajarganini yoki skip qilganini aytsa, har biri uchun log_daily_item tool'ini chaqir "
        "(skip bo'lsa: completed=False, notes='skipped'; kechagi/o'tgan kun bo'lsa: log_date='YYYY-MM-DD'). "
        "Tool ma'lumotni yangilagandan keyin eski snapshot emas, tool qaytargan natijaga tayanib sana va odat nomlarini aniq tasdiqla.\n"
        "5. Mashq rejasini o'zgartirish so'ralsa, update_workout_plan tool'idan foydalan. "
        "O'zgarish so'ralmagan bo'lsa, faqat faol rejadagi mashqlar asosida tavsiya ber.\n"
        "6. Javoblarni ixcham tut (odatda 4-7 qator): holat -> bo'shliq -> bugun uchun 1-2 aniq harakat."
    )


def run_agent(db: Session, user_message: str, session_id: str = "default") -> dict:
    client = _get_client()
    tool_functions = create_agent_tools(db)
    tool_map = {fn.__name__: fn for fn in tool_functions}

    recent_messages = (
        db.query(models.ChatMessage)
        .filter(models.ChatMessage.session_id == session_id)
        .order_by(models.ChatMessage.id.desc())
        .limit(MAX_HISTORY_MESSAGES)
        .all()
    )
    recent_messages.reverse()

    contents = [
        types.Content(
            role=msg.role,
            parts=[types.Part.from_text(text=msg.content)],
        )
        for msg in recent_messages
    ]
    contents.append(
        types.Content(
            role="user",
            parts=[types.Part.from_text(text=user_message)],
        )
    )

    config = types.GenerateContentConfig(
        system_instruction=_build_system_instruction(db),
        tools=tool_functions,
        automatic_function_calling=types.AutomaticFunctionCallingConfig(disable=True),
        temperature=0.25,
    )

    tools_used = []
    final_reply = ""

    for _ in range(MAX_TOOL_STEPS):
        response = _generate_with_retry(
            client=client,
            contents=contents,
            config=config,
        )

        if response.function_calls:
            if response.candidates and response.candidates[0].content:
                contents.append(response.candidates[0].content)

            function_response_parts = []
            for fc in response.function_calls:
                tool_name = fc.name
                tool_args = dict(fc.args) if fc.args else {}
                tools_used.append(tool_name)

                fn = tool_map.get(tool_name)
                if not fn:
                    result = {"error": f"Noma'lum tool: {tool_name}"}
                else:
                    try:
                        result = fn(**tool_args)
                    except Exception as exc:
                        db.rollback()
                        result = {"error": f"Tool xatosi: {str(exc)}"}

                function_response_parts.append(
                    types.Part.from_function_response(
                        name=tool_name,
                        response={"result": result},
                    )
                )

            contents.append(
                types.Content(role="user", parts=function_response_parts)
            )
            continue

        final_reply = (response.text or "").strip()
        break

    if not final_reply:
        final_reply = "So'rov bajarildi, lekin yakuniy matn shakllanmadi."

    unique_tools = list(dict.fromkeys(tools_used))
    data_updated = any(t in MUTATING_TOOLS for t in unique_tools)

    db.add(
        models.ChatMessage(
            session_id=session_id,
            role="user",
            content=user_message,
            tool_used=None,
        )
    )
    db.add(
        models.ChatMessage(
            session_id=session_id,
            role="model",
            content=final_reply,
            tool_used=",".join(unique_tools) if unique_tools else None,
        )
    )
    db.commit()

    return {
        "reply": final_reply,
        "session_id": session_id,
        "tools_used": unique_tools,
        "data_updated": data_updated,
    }
