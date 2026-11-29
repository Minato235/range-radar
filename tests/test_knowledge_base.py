from pathlib import Path
import re
import unittest
from unittest.mock import patch

from streamlit.testing.v1 import AppTest

from knowledge_base import DOCS_DIR, MARKDOWN_LINK, dashboard_markdown, load_documents
from market_data import completed_sessions
from range_detection import RangeRules


APP_PATH = str(Path(__file__).resolve().parents[1] / "app.py")


class KnowledgeBaseTests(unittest.TestCase):
    def test_methodology_defaults_match_scanner(self):
        document = load_documents()["methodology"].sections["trading-settings"]
        values = re.findall(r"^\| `(\w+)` \| `([\d.]+)` \|", document.markdown, re.MULTILINE)
        self.assertEqual({key: float(value) for key, value in values}, vars(RangeRules()))

    def test_internal_references_resolve(self):
        documents = load_documents()
        for source, document in documents.items():
            for _, target in MARKDOWN_LINK.findall(document.markdown):
                with self.subTest(source=source, target=target):
                    path, _, fragment = target.partition("#")
                    self.assertTrue((DOCS_DIR / path).is_file())
                    if fragment:
                        self.assertIn(fragment, documents[Path(path).stem].sections)
        self.assertEqual(
            dashboard_markdown("[Width](glossary.md#range-width)"),
            "[Width](?learn=glossary&section=range-width)",
        )

    def test_deep_link_opens_learn_section_without_opening_database(self):
        with patch("market_data.open_store") as store, patch("market_data.load_universe") as universe:
            app = AppTest.from_file(APP_PATH)
            app.query_params["learn"] = "methodology"
            app.query_params["section"] = "quality-and-candidate-selection"
            app.run()
            self.assertFalse(app.exception)
            self.assertEqual(app.radio[0].value, "Learn")
            self.assertEqual(app.selectbox(key="learn_document").value, "methodology")
            self.assertEqual(app.selectbox(key="learn_section:methodology").value, "quality-and-candidate-selection")
            self.assertTrue(any("quality = round(" in item.value for item in app.markdown))
            store.assert_not_called()
            universe.assert_not_called()

    def test_help_and_legend_use_markdown_definitions(self):
        documents = load_documents()
        app = AppTest.from_file(APP_PATH)
        app.session_state["scan"] = ([], completed_sessions(1)[0], RangeRules(), None)
        with patch("market_data.read_watchlist", return_value=[]):
            app.run()
        self.assertFalse(app.exception)
        markdown = {item.value for item in app.markdown}
        self.assertIn(documents["glossary"].sections["trading-sessions"].definition, markdown)
        self.assertIn("[Read more in Learn](?learn=glossary&section=trading-sessions)", markdown)
        for status in ("watch", "wait", "reject"):
            definition = documents["trading_rules"].sections[status].definition
            self.assertTrue(any(
                f"?learn=trading_rules&section={status}" in item.value and definition in item.value
                for item in app.caption
            ))
