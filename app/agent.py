import os
from dotenv import load_dotenv
from google import genai
from google.genai import types
from sqlalchemy.orm import Session

from app import models
from app.tools import build_coach_context, create_agent_tools

load_dotenv(override=True)

GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite")
MAX_HISTORY_MESSAGES = 12
MAX_TOOL_STEPS = 5
MUTATING_TOOLS = {"log_daily_item", "update_workout_plan"}


def _get_client() -> genai.Client:
    api_key = os.getenv("GEMINI_API_KEY", "").strip()
    if not api_key or api_key == "keyinroq_kiritamiz":
        raise ValueError("GEMINI_API_KEY to'g'ri kiritilmagan. .env faylini tekshiring.")
    return genai.Client(api_key=api_key)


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
        "1. Har doim o'zbek tilida, to'g'ridan-to'g'ri, keskin va amaliy javob ber. "
        "Bo'sh maqtov ('barakalla!', 'ajoyib!') va umumiy motivatsion gaplarni yozma.\n"
        "2. Tahlil yoki maslahat berayotganda yuqoridagi aniq raqamlarga tayan: streak, oxirgi 7 kun foizi, "
        "qolib ketgan (eng zaif) odatlar, bugun hali bajarilmagan punktlar va joriy soatni hisobga ol. "
        "Yozuv bo'lmagan kunlarni avtomatik 'yutqazilgan kun' deb keskin xulosa qilma — buni aniq ajratib ayt.\n"
        "3. Foydalanuvchi 7 kundan uzoqroq davrni (masalan, 30 kunlik) so'rasa, albatta get_stats_summary(days=...) tool'ini chaqir.\n"
        "4. Foydalanuvchi biror odatni bajarganini yoki skip qilganini aytsa, har biri uchun log_daily_item tool'ini chaqir "
        "(skip bo'lsa: completed=False, notes='skipped'; kechagi/o'tgan kun bo'lsa: log_date='YYYY-MM-DD'). "
        "Tool ma'lumotni yangilagandan keyin yuqoridagi eski snapshot emas, tool qaytargan natijaga tayanib qisqa tasdiq ber.\n"
        "5. Mashq rejasini o'zgartirish so'ralsa, update_workout_plan tool'idan foydalan. "
        "O'zgarish so'ralmagan bo'lsa, faqat faol rejadagi mashqlar asosida tavsiya ber.\n"
        "6. Javoblarni ixcham tut (odatda 3-6 qator): hozirgi holat -> asosiy bo'shliq -> bugun uchun 1-2 aniq harakat."
    )


def run_agent(db: Session, user_message: str, session_id: str = "default") -> dict:
    client = _get_client()
    tool_functions = create_agent_tools(db)
    tool_map = {fn.__name__: fn for fn in tool_functions}

    # 1. Bazadan oxirgi N ta chat xabarini yuklaymiz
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
        temperature=0.3,
    )

    tools_used = []
    final_reply = ""

    # 2. Agent Tool-Calling sikli
    for _ in range(MAX_TOOL_STEPS):
        response = client.models.generate_content(
            model=GEMINI_MODEL,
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

    # 3. Foydalanuvchi xabari va agent javobini chat_messages jadvaliga saqlaymiz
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
