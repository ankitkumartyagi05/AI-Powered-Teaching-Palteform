import asyncio
import json

import pytest

from app.services import youtube_analysis_service as analysis


def test_chapters_are_used_without_captions_or_gemini():
    metadata = {
        "title": "Linear Algebra",
        "duration_seconds": 900,
        "chapters": [
            {"title": "Vectors", "summary": "Vectors", "start_seconds": 0, "end_seconds": 400},
            {"title": "Matrices", "summary": "Matrices", "start_seconds": 400, "end_seconds": 900},
        ],
    }

    result = asyncio.run(analysis.extract_youtube_topics(metadata, []))

    assert result["source"] == "chapters"
    assert [topic["title"] for topic in result["topics"]] == ["Vectors", "Matrices"]
    assert [topic["start_seconds"] for topic in result["topics"]] == [0, 400]


def test_no_chapters_or_captions_fails_without_fabricating_topics():
    with pytest.raises(analysis.YouTubeAnalysisUnavailable, match="(?i)no accessible chapters or captions"):
        asyncio.run(analysis.extract_youtube_topics({"title": "Unknown", "chapters": []}, []))


def test_caption_topic_extraction_preserves_hindi_and_nested_timestamps(monkeypatch):
    response = {
        "topics": [
            {
                "title": "रेखीय समीकरण",
                "summary": "समीकरण का परिचय",
                "start_seconds": 20,
                "end_seconds": 100,
                "subtopics": [
                    {
                        "title": "चर",
                        "summary": "चर का अर्थ",
                        "start_seconds": 30,
                        "end_seconds": 50,
                    }
                ],
                "key_concepts": ["चर", "समीकरण"],
                "formulas": ["ax + b = 0"],
            }
        ]
    }
    monkeypatch.setattr(analysis, "generate_learning_content", lambda *_args: json.dumps(response))

    result = asyncio.run(
        analysis.extract_youtube_topics(
            {"title": "गणित", "duration_seconds": 120, "chapters": []},
            [{"sequence_no": 0, "start_seconds": 20, "end_seconds": 100, "text": "Hindi captions"}],
        )
    )

    topic = result["topics"][0]
    assert result["source"] == "captions"
    assert topic["title"] == "रेखीय समीकरण"
    assert topic["subtopics"][0]["title"] == "चर"
    assert topic["details"]["formulas"] == ["ax + b = 0"]


def test_long_caption_analysis_is_chunked_into_thirty_minute_windows(monkeypatch):
    calls = []

    def fake_generate(instruction, _title, source):
        calls.append((instruction, source))
        window_start = 1800 if "Window: 1800-2000" in instruction else 0
        window_end = window_start + (200 if window_start else 1800)
        return json.dumps({
            "topics": [{
                "title": f"Topic {window_start}",
                "summary": "Caption-grounded summary",
                "start_seconds": window_start,
                "end_seconds": window_end,
            }]
        })

    monkeypatch.setattr(analysis, "generate_learning_content", fake_generate)
    segments = [
        {"sequence_no": 0, "start_seconds": 0, "end_seconds": 1800, "text": "First 30 minutes"},
        {"sequence_no": 1, "start_seconds": 1800, "end_seconds": 2000, "text": "Next section"},
    ]

    result = asyncio.run(
        analysis.extract_youtube_topics(
            {"title": "Long Lecture", "duration_seconds": 2000, "chapters": []},
            segments,
        )
    )

    assert len(calls) == 2
    assert [topic["start_seconds"] for topic in result["topics"]] == [0, 1800]
