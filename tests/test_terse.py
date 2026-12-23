"""Terse descriptions are used only where they won their A/B test and still match their source description."""

import hashlib

from titrate import doctor
from titrate.skills import SkillInfo, terse_forms


def source(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:12]


def write(root, entries: str) -> None:
    (root / "terse").mkdir()
    (root / "terse" / "descriptions.yml").write_text(entries, encoding="utf-8")


SKILLS = [SkillInfo("alpha", "Writes alpha reports for long and detailed alpha requests.", "general", None),
          SkillInfo("beta", "Plans beta work.", "general", None)]


def test_only_winning_current_forms_are_used(tmp_path):
    write(tmp_path, f"""
- skill: alpha
  source: "{source(SKILLS[0].description)}"
  terse: "Writes alpha reports."
  use: terse
- skill: beta
  source: "{source(SKILLS[1].description)}"
  terse: "Beta plans."
  use: plain
""")
    assert terse_forms(tmp_path, SKILLS) == {"alpha": "Writes alpha reports."}


def test_a_form_written_from_an_older_description_is_ignored(tmp_path):
    write(tmp_path, '- skill: alpha\n  source: "000000000000"\n  terse: "Old."\n  use: terse\n')
    assert terse_forms(tmp_path, SKILLS) == {}


def test_no_terse_file_means_no_forms(tmp_path):
    assert terse_forms(tmp_path, SKILLS) == {}


def test_listing_with_terse_forms_costs_less():
    forms = {"alpha": "Writes alpha reports."}
    assert doctor.listing_tokens(SKILLS, forms) < doctor.listing_tokens(SKILLS)
