"""Layered guidance shared by project chat runtimes."""
from dotrix_backend.modules.intelligence.rules.service import (
    WorkspaceRules,
    WorkspaceSkills,
    layered,
)
from dotrix_backend.modules.knowledge.repository import KnowledgeRepository
from dotrix_engine.layout import AGENTS
from dotrix_engine.skills import (
    SKILLS_FOLDER,
    default_skills,
    skill_agents,
    skill_name,
    skills_guide,
)
from dotrix_engine.templates import TEMPLATES_GUIDE, default_templates


async def project_rules(
    session,
    project_id,
    handles=None,
    workspace_id=None,
    skill_snapshot=None,
    *,
    include_all_skills: bool = False,
) -> dict[str, str]:
    files = await KnowledgeRepository(session).list_files(project_id)
    names = ("base", *AGENTS, *(handles or []))
    live = {f.path: f.content for f in files if not f.deleted}
    ever = {f.path for f in files}  # a deleted template or skill stays deleted
    missing = {path: text for path, text in {**default_templates(), **default_skills()}.items() if path not in ever}
    live.update(missing)  # Virtual defaults: reading guidance never mutates the project.
    rules = {name: live[f"agent-rules/{name}.md"] for name in names if f"agent-rules/{name}.md" in live}
    for name in names:
        # Lessons accepted before lessons were removed (2026-11-13) still apply; nothing adds to them now.
        lessons = live.get(f"agent-rules/lessons/{name}.md", "").strip()
        if lessons:
            # Owners accepted these; the file's own heading is replaced by ours.
            body = "\n".join(line for line in lessons.splitlines() if not line.startswith("# "))
            rules[name] = f"{rules.get(name, '').rstrip()}\n\n## Lessons from this project\n{body.strip()}".strip()
    skills: dict[str, str] = {}
    if workspace_id is not None:
        workspace_rules = await WorkspaceRules(session).texts(workspace_id)
        rules = layered({h: t for h, t in workspace_rules.items() if h in names}, rules)
        skills = await WorkspaceSkills(session).texts(workspace_id)
    # The project's own skills win over the workspace's of the same name.
    skills |= {skill_name(p): c for p, c in live.items() if p.startswith(SKILLS_FOLDER) and p.endswith(".md")
               and "/" not in p.removeprefix(SKILLS_FOLDER)}
    if skill_snapshot is not None:
        skills = skill_snapshot
    if include_all_skills:
        rules["base"] = "\n\n".join(
            part for part in (rules.get("base", "").rstrip(), TEMPLATES_GUIDE, skills_guide(skills)) if part
        )
    else:
        # Skills for every agent go with the base rules; a skill naming its agents, with theirs only.
        shared = {name: text for name, text in skills.items() if skill_agents(text) is None}
        rules["base"] = "\n\n".join(part for part in (rules.get("base", "").rstrip(), TEMPLATES_GUIDE, skills_guide(shared)) if part)
        for name in dict.fromkeys(names[1:]):  # handles may repeat a built-in role
            own = {skill: text for skill, text in skills.items() if name in (skill_agents(text) or ())}
            if own:
                heading = "## Skills" if not shared else "## Your skills"
                rules[name] = "\n\n".join(part for part in (rules.get(name, "").rstrip(), skills_guide(own, heading)) if part)
    return rules
