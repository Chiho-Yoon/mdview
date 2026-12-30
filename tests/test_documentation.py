"""Keep the public guides navigable on case-sensitive hosts and in source archives."""
from pathlib import Path
import re
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
from research import layout


class DocumentationTests(unittest.TestCase):
    def test_local_links_and_images(self):
        pages = [*ROOT.glob("README*.md"), *(ROOT / "docs").glob("*.md")]
        for page in pages:
            text = page.read_text()
            for link in re.findall(r'\]\(([^)]+)\)|<img [^>]*src="([^"]+)"', text):
                href = link[0] or link[1]
                if href.startswith(("https://", "mailto:")):
                    continue
                with self.subTest(page=page.name, link=href):
                    path, _, anchor = href.partition("#")
                    target = page
                    if path:
                        target = page.parent
                        for part in Path(path).parts:
                            if part == "..":
                                target = target.parent
                            else:
                                self.assertIn(part, {child.name for child in target.iterdir()})
                                target = target / part
                    self.assertTrue(target.resolve().is_relative_to(ROOT))
                    if anchor:
                        titles = re.findall(r"^#+ (.+)$", target.read_text(), re.M)
                        self.assertIn(anchor, {t.lower().replace(" ", "-") for t in titles})

    def test_research_examples_match_the_standard_template(self):
        for lang, suffix in (("en", ""), ("ko", ".ko")):
            with self.subTest(language=lang):
                master = (layout.template_dir(lang) / "README.md").read_text()
                preview = layout.workspace_guide(master, layout.builtin(lang), lang == "ko")
                tree = re.search(r"^```text\n.+?^```", preview, re.M | re.S)
                self.assertIsNotNone(tree)
                self.assertIn(tree.group(), (ROOT / "docs" / f"GUIDE{suffix}.md").read_text())
