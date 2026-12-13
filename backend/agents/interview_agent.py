"""Agent 7 - Interview Coach (mock interviews).

* Builds a personalised question plan: retrieval (FAISS) over a curated
  question bank using the student's role + skills, plus Gemini-generated
  questions about the student's own projects.
* Runs its own LangGraph for every answer:
      evaluate -> (follow_up | next_question | finish)
  A weak answer triggers an adaptive follow-up question, like a real interviewer.
"""
from __future__ import annotations

import re
from typing import TypedDict

from langgraph.graph import END, START, StateGraph

from ..llm import llm
from ..tools.question_bank import QUESTIONS
from ..tools.skills_taxonomy import ROLES, requirement_options
from ..vector_store import VectorStore
from .state import as_list

MAX_FOLLOWUPS = 2
_STOP = {"and", "the", "with", "for", "of", "to", "in", "or", "a", "an", "is", "are", "be", "by", "on", "as", "it", "its", "your", "you", "if", "at", "from"}


# ------------------------------------------------------------------ plan
def _project_questions(profile: dict, role: str, n: int) -> list[dict]:
    projects = [p for p in profile.get("projects", []) if isinstance(p, dict) and p.get("title")]
    if not projects or n <= 0:
        return []
    if llm.available:
        ai = llm.generate_json(
            f"""You are interviewing a fresher for a {role} role. Write {n} probing interview
questions about the candidate's own projects below (design choices, challenges, trade-offs).
Return ONLY JSON: [{{"question": str, "topic": str, "key_points": [3-5 short expected points]}}]

PROJECTS:
""" + "\n".join(f"- {p['title']}: {p.get('description', '')[:300]} (tech: {', '.join(p.get('technologies', []))})" for p in projects[:4])
        )
        out = []
        for i, q in enumerate(as_list(ai)):
            if isinstance(q, dict) and q.get("question"):
                out.append({"id": f"proj{i}", "type": "project", "topic": str(q.get("topic") or "Projects"),
                            "difficulty": "medium", "question": str(q["question"]),
                            "key_points": [str(k) for k in as_list(q.get("key_points"))][:5]})
        if out:
            return out[:n]
    out = []
    for i, p in enumerate(projects[:n]):
        tech = ", ".join(p.get("technologies", [])[:3]) or "your tech stack"
        out.append({
            "id": f"proj{i}", "type": "project", "topic": "Projects", "difficulty": "medium",
            "question": f"Walk me through your project '{p['title']}'. Why did you choose {tech}, what was your role, and what was the hardest challenge?",
            "key_points": ["problem statement and motivation", "architecture or approach", f"why {tech}", "your individual contribution", "challenge faced and how it was solved", "results or metrics"],
        })
    return out


def create_interview_plan(profile: dict, role: str, num_questions: int = 6, mode: str = "mixed") -> list[dict]:
    num_questions = max(3, min(num_questions, 15))
    skills = profile.get("skills", [])
    role_skills = [o for r in ROLES.get(role, {}).get("required", []) for o in requirement_options(r)]
    query = f"{role} interview. Skills: {', '.join(skills[:15])}. Role needs: {', '.join(role_skills)}"

    technical = [q for q in QUESTIONS if q["type"] == "technical"]
    behavioural = [q for q in QUESTIONS if q["type"] in ("hr", "behavioral") and q["id"] != "hr1"]
    intro = next(q for q in QUESTIONS if q["id"] == "hr1")

    def retrieve(pool: list[dict], k: int) -> list[dict]:
        if k <= 0:
            return []
        store = VectorStore().build([f"{q['topic']}: {q['question']} {' '.join(q['key_points'])}" for q in pool], pool)
        return [q for q, _ in store.search(query, k=k)]

    if mode == "hr":
        plan = [intro] + retrieve(behavioural, num_questions - 1)
    elif mode == "technical":
        proj = _project_questions(profile, role, 1)
        plan = proj + retrieve(technical, num_questions - len(proj))
    else:  # mixed
        proj = _project_questions(profile, role, 1)
        n_beh = 1 if num_questions >= 4 else 0
        n_tech = num_questions - 1 - len(proj) - n_beh
        plan = [intro] + proj + retrieve(technical, n_tech) + retrieve(behavioural, n_beh)
    return [{**q, "is_followup": False} for q in plan[:num_questions]]


# ------------------------------------------------------------ evaluation
def _tokens(text: str) -> list[str]:
    return [w for w in re.findall(r"[a-z0-9+#]+", text.lower()) if w not in _STOP]


def keyword_evaluate(question: dict, answer: str) -> dict:
    """Offline evaluator: key-point coverage + length + structure."""
    words = set(_tokens(answer))
    n_words = len(answer.split())
    covered, missed = [], []
    for kp in question.get("key_points", []):
        kws = [w for w in _tokens(kp) if len(w) > 2] or _tokens(kp)
        hits = sum(1 for w in kws if w in words or (len(w) >= 5 and any(a.startswith(w[:5]) for a in words)))
        (covered if kws and hits / len(kws) >= 0.5 else missed).append(kp)
    n_kp = len(question.get("key_points", [])) or 1
    coverage = len(covered) / n_kp
    length_bonus = 0 if n_words < 20 else 1 if n_words < 50 else 2
    score = 1 + 7 * coverage + length_bonus
    if question.get("type") in ("hr", "behavioral") and re.search(r"\b(result|learned|achieved|outcome|improved)\b", answer, re.I):
        score += 0.5
    if n_words < 6:
        score = min(score, 1.0)
    score = round(max(0.0, min(10.0, score)), 1)

    improvements = [f"Cover: {m}" for m in missed[:4]]
    if n_words < 40:
        improvements.append("Elaborate more - aim for 60-150 words with an example.")
    if question.get("type") in ("hr", "behavioral"):
        improvements.append("Structure the answer with STAR: Situation, Task, Action, Result.")
    return {
        "score": score,
        "feedback": f"You covered {len(covered)} of {n_kp} expected points." + (" Good depth." if score >= 7 else " Add more specifics and examples."),
        "strengths": [f"Mentioned: {c}" for c in covered[:4]] or ["Attempted the question"],
        "improvements": improvements,
        "covered_points": covered,
        "missed_points": missed,
        "ideal_answer": "A strong answer would cover: " + "; ".join(question.get("key_points", [])) + ".",
        "evaluator": "rules",
    }


def llm_evaluate(question: dict, answer: str, role: str) -> dict | None:
    if not llm.available:
        return None
    ai = llm.generate_json(
        f"""You are a strict but encouraging technical interviewer hiring a fresher for "{role}".
Evaluate the candidate's answer.

QUESTION: {question['question']}
EXPECTED KEY POINTS: {'; '.join(question.get('key_points', []))}
CANDIDATE ANSWER: \"\"\"{answer[:4000]}\"\"\"

Return ONLY JSON:
{{"score": number 0-10, "feedback": "2-3 sentences", "strengths": [str], "improvements": [str],
  "covered_points": [str], "missed_points": [str], "ideal_answer": "a model answer in 80-120 words"}}"""
    )
    if not isinstance(ai, dict) or "score" not in ai:
        return None
    try:
        ai["score"] = round(max(0.0, min(10.0, float(ai["score"]))), 1)
    except (TypeError, ValueError):
        return None
    for k in ("strengths", "improvements", "covered_points", "missed_points"):
        ai[k] = [str(x) for x in as_list(ai.get(k))]
    ai["feedback"] = str(ai.get("feedback", ""))
    ai["ideal_answer"] = str(ai.get("ideal_answer", ""))
    ai["evaluator"] = "gemini"
    return ai


# ----------------------------------------------------------- the graph
class InterviewState(TypedDict, total=False):
    role: str
    plan: list[dict]          # remaining questions
    current: dict             # question being answered
    answer: str
    history: list[dict]       # [{question, answer, evaluation}]
    followups_used: int
    evaluation: dict
    next_question: dict | None
    done: bool
    report: dict


def evaluate_node(state: InterviewState) -> dict:
    q, answer = state["current"], state.get("answer", "").strip()
    evaluation = llm_evaluate(q, answer, state.get("role", "")) or keyword_evaluate(q, answer)
    history = list(state.get("history", [])) + [{"question": q, "answer": answer, "evaluation": evaluation}]
    return {"evaluation": evaluation, "history": history}


def route_after_evaluation(state: InterviewState) -> str:
    ev, q = state["evaluation"], state["current"]
    if (ev["score"] < 5 and not q.get("is_followup") and q.get("type") != "hr"
            and state.get("followups_used", 0) < MAX_FOLLOWUPS and ev.get("missed_points")):
        return "follow_up"
    return "next_question" if state.get("plan") else "finish"


def follow_up_node(state: InterviewState) -> dict:
    q, ev = state["current"], state["evaluation"]
    missed = ev.get("missed_points", [])[:3]
    question = None
    if llm.available:
        question = llm.generate(
            f"As an interviewer, ask ONE short follow-up question (max 30 words) that nudges the candidate "
            f"to address these missed points: {'; '.join(missed)}. Original question: {q['question']}. "
            f"Candidate said: {state.get('answer', '')[:800]}. Return only the question.",
            temperature=0.5,
        )
    question = (question or f"Let's dig a little deeper - can you explain {missed[0]}" + "?").strip().strip('"')
    follow = {"id": q["id"] + "_f", "type": q["type"], "topic": q["topic"], "difficulty": q.get("difficulty", "medium"),
              "question": question, "key_points": missed, "is_followup": True}
    return {"next_question": follow, "followups_used": state.get("followups_used", 0) + 1, "done": False}


def next_question_node(state: InterviewState) -> dict:
    plan = list(state.get("plan", []))
    nxt = plan.pop(0)
    return {"next_question": nxt, "plan": plan, "done": False}


def finish_node(state: InterviewState) -> dict:
    return {"next_question": None, "done": True, "report": build_report(state.get("history", []), state.get("role", ""))}


def build_report(history: list[dict], role: str) -> dict:
    if not history:
        return {"overall_score": 0, "verdict": "No answers yet", "topics": [], "summary": ""}
    scores = [h["evaluation"]["score"] for h in history]
    overall = round(10 * sum(scores) / len(scores))
    topics: dict[str, list[float]] = {}
    for h in history:
        topics.setdefault(h["question"]["topic"], []).append(h["evaluation"]["score"])
    topic_rows = [{"topic": t, "score": round(sum(v) / len(v), 1)} for t, v in topics.items()]
    topic_rows.sort(key=lambda r: r["score"])
    verdict = "Interview-ready" if overall >= 75 else "Almost there" if overall >= 50 else "Needs more practice"
    weak = [r["topic"] for r in topic_rows if r["score"] < 6][:3]
    strong = [r["topic"] for r in reversed(topic_rows) if r["score"] >= 7][:3]

    summary = None
    if llm.available:
        summary = llm.generate(
            f"Write a 4-sentence mock-interview debrief for a fresher targeting {role}. Overall {overall}/100 ({verdict}). "
            f"Strong topics: {', '.join(strong) or 'none'}. Weak topics: {', '.join(weak) or 'none'}. "
            f"Give 2 specific practice actions.", temperature=0.5)
    if not summary:
        summary = (f"Overall score {overall}/100 - {verdict}. "
                   + (f"Strong areas: {', '.join(strong)}. " if strong else "")
                   + (f"Revise: {', '.join(weak)}. " if weak else "")
                   + "Practise answering aloud with examples and use the STAR method for behavioural questions.")
    return {"overall_score": overall, "verdict": verdict, "topics": topic_rows,
            "strong_topics": strong, "weak_topics": weak, "questions_answered": len(history), "summary": summary.strip()}


def build_interview_graph():
    g = StateGraph(InterviewState)
    g.add_node("evaluate", evaluate_node)
    g.add_node("follow_up", follow_up_node)
    g.add_node("next_question", next_question_node)
    g.add_node("finish", finish_node)
    g.add_edge(START, "evaluate")
    g.add_conditional_edges("evaluate", route_after_evaluation,
                            {"follow_up": "follow_up", "next_question": "next_question", "finish": "finish"})
    for node in ("follow_up", "next_question", "finish"):
        g.add_edge(node, END)
    return g.compile()


interview_graph = build_interview_graph()
