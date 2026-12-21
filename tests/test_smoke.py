"""Starter smoke tests to verify the hackathon environment scaffold."""

from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def test_core_config_files_exist() -> None:
    required = [
        "pyproject.toml",
        ".gitignore",
        ".env.example",
        "SECURITY.md",
        "CONTRIBUTING.md",
        "AGENTS.md",
    ]
    missing = [name for name in required if not (ROOT / name).is_file()]
    assert not missing, f"Missing required files: {missing}"


def test_specialist_agents_exist() -> None:
    agents_dir = ROOT / ".agents" / "agents"
    agent_files = sorted(agents_dir.glob("*.md"))
    assert len(agent_files) == 7, f"Expected 7 agents, found {len(agent_files)}"


def test_reusable_skills_exist() -> None:
    skills_dir = ROOT / ".agents" / "skills"
    skill_files = sorted(skills_dir.glob("*/SKILL.md"))
    assert len(skill_files) == 10, f"Expected 10 skills, found {len(skill_files)}"
