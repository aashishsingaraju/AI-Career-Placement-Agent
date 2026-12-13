"""The multi-agent career workflow, orchestrated with LangGraph.

    START
      |
  [Resume Analyzer] -> [Role Recommender] -> [Job Scout] --(<3 jobs, retry)--> [Job Scout]
                                                   |
                                               (enough jobs)
                                                   v
                     [Skill Gap Analyst] -> [Roadmap Planner] -> [Career Advisor] -> END

All agents share one typed state (CareerState). The mock-interview agent
runs as its own graph (see interview_agent.py) because it is interactive.
"""
from __future__ import annotations

from langgraph.graph import END, START, StateGraph

from .advisor_agent import career_advisor_node
from .job_agent import job_scout_node, route_after_job_search
from .resume_agent import resume_analyzer_node
from .roadmap_agent import roadmap_node
from .role_agent import role_recommender_node
from .skill_gap_agent import skill_gap_node
from .state import CareerState


def build_career_graph():
    g = StateGraph(CareerState)
    g.add_node("resume_analyzer", resume_analyzer_node)
    g.add_node("role_recommender", role_recommender_node)
    g.add_node("job_scout", job_scout_node)
    g.add_node("skill_gap_analyst", skill_gap_node)
    g.add_node("roadmap_planner", roadmap_node)
    g.add_node("career_advisor", career_advisor_node)

    g.add_edge(START, "resume_analyzer")
    g.add_edge("resume_analyzer", "role_recommender")
    g.add_edge("role_recommender", "job_scout")
    g.add_conditional_edges("job_scout", route_after_job_search,
                            {"retry": "job_scout", "continue": "skill_gap_analyst"})
    g.add_edge("skill_gap_analyst", "roadmap_planner")
    g.add_edge("roadmap_planner", "career_advisor")
    g.add_edge("career_advisor", END)
    return g.compile()


career_graph = build_career_graph()


def run_career_pipeline(resume_text: str, resume_links: list[str] | None = None, target_role: str | None = None,
                        location: str = "India", weeks: int = 8, hours_per_week: int = 10) -> dict:
    initial: CareerState = {
        "resume_text": resume_text,
        "resume_links": resume_links or [],
        "target_role": target_role or None,
        "location": location,
        "weeks": weeks,
        "hours_per_week": hours_per_week,
        "search_attempts": 0,
        "agent_log": [],
    }
    return career_graph.invoke(initial)
