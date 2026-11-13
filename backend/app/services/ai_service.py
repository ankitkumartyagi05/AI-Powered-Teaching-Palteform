import json
from typing import Dict, List


def build_default_topics(title: str, duration_seconds: int) -> List[Dict]:
    total = max(300, duration_seconds or 3600)
    parts = max(2, min(6, total // 900))
    chunk = total / parts
    topics = []
    for idx in range(parts):
        start = round(idx * chunk, 2)
        end = round((idx + 1) * chunk, 2)
        topics.append(
            {
                "title": f"{title} — Module {idx + 1}",
                "summary": f"Core concepts covered between {int(start // 60)}m and {int(end // 60)}m.",
                "start_seconds": start,
                "end_seconds": end,
                "sort_order": idx,
            }
        )
    return topics


def generate_grounded_notes(title: str, segments_text: List[str], format_type: str = "structured") -> str:
    joined = "\n".join(f"- {line}" for line in segments_text[:12] if line.strip())
    if not joined:
        joined = f"- Overview and core takeaways from {title}."
    if format_type == "cornell":
        return f"# Cornell Notes: {title}\n\n## Key Cues & Questions\n- What is the central thesis?\n- How do the examples connect?\n\n## Detailed Notes\n{joined}\n\n## Summary\nReview the key concepts above before taking the practice quiz."
    if format_type == "bullet":
        return f"# Quick Bullet Summary: {title}\n\n{joined}"
    return f"# Structured Study Notes: {title}\n\n## Key Concepts\n{joined}\n\n## Actionable Review\n- Practice recalling each concept without looking at the transcript."


def generate_topic_explanation_text(
    topic_title: str, context_lines: List[str], reading_level: str, custom_question: str = ""
) -> str:
    evidence = " ".join(context_lines[:5]).strip() or f"Key principles of {topic_title}."
    q_block = f"\n\n### Answer to Your Question\nRegarding *{custom_question}*: {evidence}" if custom_question else ""
    return (
        f"### {topic_title} ({reading_level.title()} Explanation)\n\n"
        f"{evidence}\n\n"
        f"**Why it matters:** Mastering this section unlocks the next 1-hour focus segment."
        f"{q_block}"
    )


def generate_mermaid_code(topic_title: str, diagram_type: str = "flowchart") -> str:
    safe_title = topic_title.replace('"', "'")[:50]
    if diagram_type == "mindmap":
        return f"mindmap\n  root(({safe_title}))\n    Core Principles\n      Definitions\n      Key Examples\n    Applications\n      Practice Quiz\n      Mastery"
    if diagram_type == "sequence":
        return f"sequenceDiagram\n  participant Learner\n  participant Lecture\n  Learner->>Lecture: Watch {safe_title}\n  Lecture-->>Learner: Core Concepts & Examples\n  Learner->>Lecture: Verify with Practice Quiz"
    return f'flowchart TD\n  A["{safe_title}"] --> B["Core Concepts"]\n  B --> C["Worked Examples"]\n  C --> D["Practice Quiz Mastery"]'


def generate_quiz_questions(title: str, topics: List[Dict], count: int = 5) -> List[Dict]:
    items = []
    pool = topics or [{"id": None, "title": title, "summary": f"Core ideas of {title}"}]
    for i in range(count):
        t = pool[i % len(pool)]
        t_title = t.get("title") or title
        items.append(
            {
                "topic_id": t.get("id"),
                "question_text": f"Which statement best summarizes a key takeaway from '{t_title}'?",
                "explanation": f"In '{t_title}', focus is placed on understanding and applying the foundational concepts presented in the lecture.",
                "options": [
                    {"text": f"Applying the core principles explained in {t_title}", "is_correct": True},
                    {"text": "Skipping foundational definitions altogether", "is_correct": False},
                    {"text": "Memorizing unrelated timestamps without context", "is_correct": False},
                    {"text": "Ignoring worked examples from the session", "is_correct": False},
                ],
            }
        )
    return items

