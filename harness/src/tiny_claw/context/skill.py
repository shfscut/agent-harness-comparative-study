"""对应 internal/context/skill.go"""

from __future__ import annotations

import os
from dataclasses import dataclass

MIN_RESULT_LEN = 50


@dataclass
class Skill:
    name: str
    description: str
    body: str


class SkillLoader:
    def __init__(self, work_dir: str) -> None:
        self.work_dir = work_dir

    def load_all(self) -> str:
        skills_dir = os.path.join(self.work_dir, ".claw", "skills")
        if not os.path.isdir(skills_dir):
            return ""

        skills: list[Skill] = []
        for root, _dirs, files in os.walk(skills_dir):
            if "SKILL.md" in files:
                skill_path = os.path.join(root, "SKILL.md")
                try:
                    with open(skill_path, encoding="utf-8") as f:
                        raw = f.read()
                except OSError:
                    continue
                skill = _parse_skill_md(raw)
                if skill is not None:
                    skills.append(skill)

        if not skills:
            return ""

        lines = ["## 可用专业技能\n"]
        for skill in skills:
            lines.append(f"### {skill.name}")
            lines.append(f"{skill.description}\n")
            lines.append(skill.body)
            lines.append("")

        result = "\n".join(lines)
        if len(result) < MIN_RESULT_LEN:
            return ""

        return result


def _parse_skill_md(raw: str) -> Skill | None:
    parts = raw.split("---")
    if len(parts) < 3:
        return None

    frontmatter = parts[1]
    body = "---".join(parts[2:]).strip()

    name = ""
    description = ""
    for line in frontmatter.splitlines():
        line = line.strip()
        if line.startswith("name:"):
            name = line[len("name:"):].strip()
        elif line.startswith("description:"):
            description = line[len("description:"):].strip()

    if not name:
        return None

    return Skill(name=name, description=description, body=body)
