import json
from datetime import date, timedelta
from openai import OpenAI
import os

from ai_module.user_memory_db import (
    get_user_profile,
    get_last_days_checkins,
    get_checkins_between,
    get_weight_history,
)
from ai_module.product_db import (
    get_product_knowledge_dict,
)


client = OpenAI(
    api_key=os.getenv("OPENAI_API_KEY")
)


def calculate_weight_goal_progress(
    starting_weight,
    current_weight,
    target_weight,
) -> dict:
    if any(
        value is None
        for value in [
            starting_weight,
            current_weight,
            target_weight,
        ]
    ):
        return {
            "starting_weight": starting_weight,
            "current_weight": current_weight,
            "target_weight": target_weight,
            "progress_percent": None,
            "remaining_kg": None,
            "status": "missing_data",
        }

    starting_weight = float(starting_weight)
    current_weight = float(current_weight)
    target_weight = float(target_weight)

    # No change is required
    if starting_weight == target_weight:
        return {
            "starting_weight": starting_weight,
            "current_weight": current_weight,
            "target_weight": target_weight,
            "progress_percent": 100,
            "remaining_kg": 0,
            "status": "completed",
        }

    # Weight-loss objective
    if target_weight < starting_weight:
        total_needed = starting_weight - target_weight
        achieved = starting_weight - current_weight

        progress = (achieved / total_needed) * 100
        remaining = max(current_weight - target_weight, 0)

        completed = current_weight <= target_weight

    # Weight-gain objective
    else:
        total_needed = target_weight - starting_weight
        achieved = current_weight - starting_weight

        progress = (achieved / total_needed) * 100
        remaining = max(target_weight - current_weight, 0)

        completed = current_weight >= target_weight

    progress = round(
        max(0, min(progress, 100)),
        1,
    )

    remaining = round(remaining, 1)

    if completed:
        status = "completed"
    elif progress <= 0:
        status = "started"
    elif progress >= 75:
        status = "almost_there"
    else:
        status = "in_progress"

    return {
        "starting_weight": starting_weight,
        "current_weight": current_weight,
        "target_weight": target_weight,
        "progress_percent": progress,
        "remaining_kg": remaining,
        "status": status,
    }

def normalize_dashboard_language(language: str | None) -> str:
    language = str(language or "ar").lower().strip()

    if language.startswith("fr"):
        return "fr"

    if language.startswith("en"):
        return "en"

    return "ar"


def translate_weight_status(
    status: str | None,
    language: str,
) -> str | None:
    if status is None:
        return None

    language = normalize_dashboard_language(language)

    translations = {
        "missing_data": {"en": "Missing data", "fr": "Données manquantes", "ar": "بيانات غير مكتملة"},
        "completed": {"en": "Goal reached", "fr": "Objectif atteint", "ar": "تم تحقيق الهدف"},
        "started": {"en": "Getting started", "fr": "Début du parcours", "ar": "بداية المسار"},
        "almost_there": {"en": "Almost there", "fr": "Presque atteint", "ar": "اقتربت من الهدف"},
        "in_progress": {"en": "In progress", "fr": "En cours", "ar": "قيد التقدم"},
    }

    return translations.get(status, {}).get(language, status)


def translate_weight_trend(
    trend: str | None,
    language: str,
) -> str | None:
    if trend is None:
        return None

    language = normalize_dashboard_language(language)

    translations = {
        "possible_loss": {"en": "Possible weight loss", "fr": "Perte de poids possible", "ar": "احتمال فقدان الوزن"},
        "possible_gain": {"en": "Possible weight gain", "fr": "Prise de poids possible", "ar": "احتمال زيادة الوزن"},
        "stable": {"en": "Stable", "fr": "Stable", "ar": "مستقر"},
        "unknown": {"en": "Unknown", "fr": "Inconnu", "ar": "غير معروف"},
    }

    return translations.get(trend, {}).get(language, trend)

def percentage_change(
    current: float,
    previous: float,
) -> float | None:
    if previous == 0:
        return None

    return round(
        ((current - previous) / previous)
        * 100,
        1,
    )

def build_weekly_metrics(
    current_week: list[dict],
    previous_week: list[dict],
) -> dict:
    current_activity = sum(
        float(
            item.get(
                "activity_calories_burned"
            )
            or 0
        )
        for item in current_week
    )

    previous_activity = sum(
        float(
            item.get(
                "activity_calories_burned"
            )
            or 0
        )
        for item in previous_week
    )

    current_calories = sum(
        float(
            item.get("calories_in")
            or 0
        )
        for item in current_week
    )

    previous_calories = sum(
        float(
            item.get("calories_in")
            or 0
        )
        for item in previous_week
    )

    current_sugar_days = sum(
        1
        for item in current_week
        if "high_sugar" in (
            item.get("food_patterns")
            or []
        )
    )

    previous_sugar_days = sum(
        1
        for item in previous_week
        if "high_sugar" in (
            item.get("food_patterns")
            or []
        )
    )

    return {
        "current_checkin_days": len(
            current_week
        ),
        "previous_checkin_days": len(
            previous_week
        ),
        "activity_change_percent": (
            percentage_change(
                current_activity,
                previous_activity,
            )
        ),
        "calories_change_percent": (
            percentage_change(
                current_calories,
                previous_calories,
            )
        ),
        "current_sugar_days": (
            current_sugar_days
        ),
        "previous_sugar_days": (
            previous_sugar_days
        ),
        "sugar_days_change": (
            current_sugar_days
            - previous_sugar_days
        ),
    }

def generate_weekly_ai_summary(
    metrics: dict,
    language: str = "ar",
) -> str:
    language = normalize_dashboard_language(language)

    language_names = {
        "en": "English",
        "fr": "French",
        "ar": "Arabic",
    }

    language_name = language_names[language]

    prompt = f"""
Create a short personalized weekly wellness summary.

STRICT OUTPUT LANGUAGE: {language_name}
Write the entire response only in {language_name}.
Do not mix Arabic, French, and English.

Calculated metrics:
{json.dumps(metrics, ensure_ascii=False)}

Rules:
- Use only the supplied metrics.
- Maximum 3 short sentences.
- Mention one improvement when available.
- Mention an improvement opportunity only when the supplied metrics clearly support it.
- A value of zero for sugar days means no high-sugar days were detected; do not say the user failed to track sugar.
- If previous-week data is missing, do not claim improvement or decline compared with last week.
- Be motivating.
- Do not invent percentages.
- Do not diagnose.
"""

    try:
        response = (
            client.chat.completions.create(
                model="gpt-4o-mini",
                messages=[
                    {
                        "role": "system",
                        "content": (
                            f"Respond only in {language_name}. "
                            "Use only the calculated "
                            "metrics supplied."
                        ),
                    },
                    {
                        "role": "user",
                        "content": prompt,
                    },
                ],
                temperature=0.2,
            )
        )

        return (
            response.choices[0]
            .message.content
            .strip()
        )

    except Exception:
        fallback_messages = {
            "en": (
                "Your weekly summary is temporarily "
                "unavailable."
            ),
            "fr": (
                "Votre résumé hebdomadaire est "
                "temporairement indisponible."
            ),
            "ar": (
                "ملخصك الأسبوعي غير متاح مؤقتًا."
            ),
        }

        return fallback_messages[language]

def build_graph_data(
    checkins: list[dict],
    weight_history: list[dict],
    language: str = "ar",
) -> dict:
    return {
        "calories": [
            {
                "date": row.get(
                    "checkin_date"
                ),
                "calories_in": row.get(
                    "calories_in"
                ),
                "calories_burned": row.get(
                    "total_calories_burned"
                ),
                "net_calories": row.get(
                    "net_calories"
                ),
            }
            for row in checkins
        ],
        "activity": [
            {
                "date": row.get(
                    "checkin_date"
                ),
                "activity_minutes": row.get(
                    "activity_minutes"
                ),
                "activity_calories": row.get(
                    "activity_calories_burned"
                ),
                "steps": row.get(
                    "daily_steps"
                ),
            }
            for row in checkins
        ],
        "weight": [
            {
                "date": row.get(
                    "logged_at"
                ),
                "weight": row.get(
                    "weight"
                ),
            }
            for row in weight_history
        ],
        "consistency": [
            {
                "date": row.get(
                    "checkin_date"
                ),
                "consistency_score": row.get(
                    "consistency_score"
                ),
            }
            for row in checkins
        ],
        "checkins": [
            {
                "date": row.get(
                    "checkin_date"
                ),
                "checkin_count": row.get(
                    "checkin_count"
                ),
            }
            for row in checkins
        ],
        "weight_trend": [
            {
                "date": row.get(
                    "checkin_date"
                ),
                "estimated_weekly_change_kg": (
                    row.get(
                        "estimated_weekly_weight_change_kg"
                    )
                ),
                "trend": row.get(
                    "weight_trend"
                ),
                "trend_display": (
                    translate_weight_trend(
                        row.get("weight_trend"),
                        language,
                    )
                ),
            }
            for row in checkins
        ],
    }

def build_dashboard(
    user_code: str,
) -> dict:
    profile = get_user_profile(user_code)
    print("DASHBOARD USER =", user_code)
    print("DASHBOARD PROFILE =", profile)
    print("DASHBOARD LANGUAGE =", profile.get("language"))

    language = normalize_dashboard_language(
        profile.get("language")
    )

    current_week = get_last_days_checkins(
        user_code,
        7,
    )

    today = date.today()

    previous_end = (
        today - timedelta(days=7)
    )

    previous_start = (
        today - timedelta(days=13)
    )

    previous_week = get_checkins_between(
        user_code,
        str(previous_start),
        str(previous_end),
    )

    weekly_metrics = build_weekly_metrics(
        current_week,
        previous_week,
    )

    weekly_summary = (
        generate_weekly_ai_summary(
            weekly_metrics,
            language,
        )
    )

    weight_history = get_weight_history(user_code)

    latest_weight = profile.get("weight")

    if weight_history:
        latest_weight = weight_history[-1]["weight"]

    starting_weight = (
        profile.get("starting_weight")
        or profile.get("weight")
    )

    current_weight = latest_weight
    target_weight = profile.get("target_weight")

    weight_progress = (
        calculate_weight_goal_progress(
            starting_weight,
            current_weight,
            target_weight,
        )
    )

    weight_progress["status_display"] = (
        translate_weight_status(
            weight_progress.get("status"),
            language,
        )
    )
    return {
        "weight_goal_progress": (
            weight_progress
        ),
        "weekly_metrics": weekly_metrics,
        "weekly_ai_summary": weekly_summary,
        "graphs": build_graph_data(
            current_week,
            weight_history,
            language,
        ),
    }

