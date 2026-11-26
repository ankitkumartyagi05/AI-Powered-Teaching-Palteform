import json
from types import SimpleNamespace

import pytest

from app.services import ai_service


def test_learning_content_requires_configured_gemini_key(monkeypatch):
    monkeypatch.setattr(
        ai_service,
        "get_settings",
        lambda: SimpleNamespace(AI_PROVIDER="gemini", GEMINI_API_KEY="replace-me"),
    )

    with pytest.raises(ai_service.AIConfigurationError, match="GEMINI_API_KEY"):
        ai_service.generate_learning_content("Explain", "Topic", "lecture transcript")


def test_quiz_parser_accepts_only_complete_four_choice_questions():
    response = json.dumps(
        {
            "questions": [
                {
                    "question_text": "Which claim appears in the source?",
                    "explanation": "The transcript states this directly.",
                    "options": [
                        {"text": "Claim from source", "is_correct": True},
                        {"text": "Other A", "is_correct": False},
                        {"text": "Other B", "is_correct": False},
                        {"text": "Other C", "is_correct": False},
                    ],
                }
            ]
        }
    )

    assert len(ai_service.parse_quiz_questions(response, 1)) == 1
    with pytest.raises(ai_service.AIProviderError, match="answer choices"):
        ai_service.parse_quiz_questions(response.replace('"is_correct": false', '"is_correct": true', 1), 1)
