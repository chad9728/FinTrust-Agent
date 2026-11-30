import hashlib
import json
import tempfile
import unittest
from pathlib import Path
import support  # Adds src/ for the documented plain unittest command.

from fintrust_agent.ingestion.markdown import MarkdownParseError, content_hash, parse_documents, parse_markdown

FRONT = """---
doc_id: demo
 document_version: bad
---
"""


def document(extra=""):
    return f"""---
doc_id: demo
document_version: \"1.0\"
report_period: \"2024-FY\"
effective_date: \"2024-03-01\"
source_uri: \"synthetic://demo\"
license: \"CC0-1.0\"
{extra}---
# 根标题
<!-- page: 2 -->
## 第一部分
第一段。
### 子部分
| 指标 | 数值 |
|---|---:|
| 净利润 | 3.0 |
## 第二部分
第二段。
"""


class ParserTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.root = Path(self.temporary.name)

    def tearDown(self):
        self.temporary.cleanup()

    def write(self, text, name="doc.md"):
        path = self.root / name
        path.write_text(text, encoding="utf-8")
        return path

    def test_metadata_hierarchy_pages_and_fields(self):
        units = parse_markdown(self.write(document()))
        self.assertEqual(len(units), 3)
        first = units[0]
        self.assertEqual(first.doc_id, "demo")
        self.assertEqual(first.document_version, "1.0")
        self.assertEqual(first.section_path, ("根标题", "第一部分"))
        self.assertEqual(first.page, 2)
        self.assertEqual(first.anchor, "第一部分")
        self.assertEqual(first.report_period, "2024-FY")
        self.assertEqual(first.effective_date, "2024-03-01")
        self.assertEqual(first.source_uri, "synthetic://demo")
        self.assertEqual(first.license, "CC0-1.0")
        self.assertEqual(units[1].section_path, ("根标题", "第一部分", "子部分"))
        self.assertEqual(units[2].section_path, ("根标题", "第二部分"))
        self.assertTrue(first.content_hash.startswith("sha256:"))

    def test_companion_and_explicit_metadata_precedence(self):
        path = self.write(document())
        path.with_suffix(".metadata.json").write_text(
            json.dumps({"doc_id": "companion", "document_version": "2.0"}), encoding="utf-8"
        )
        units = parse_markdown(path)
        self.assertEqual(units[0].doc_id, "companion")
        self.assertEqual(units[0].document_version, "2.0")
        overridden = parse_markdown(path, metadata={"doc_id": "explicit"})
        self.assertEqual(overridden[0].doc_id, "explicit")

    def test_hash_contract_is_nfkc_newline_normalized_text_only(self):
        expected = "sha256:" + hashlib.sha256("12".encode("utf-8")).hexdigest()
        self.assertEqual(content_hash("１２\r\n"), expected)
        self.assertEqual(content_hash("12\n"), expected)
        self.assertNotEqual(content_hash("12"), content_hash("13"))

    def test_content_change_changes_hash(self):
        path = self.write(document())
        before = parse_markdown(path)
        path.write_text(document().replace("第一段", "变更后第一段"), encoding="utf-8")
        after = parse_markdown(path)
        self.assertNotEqual(before[0].content_hash, after[0].content_hash)

    def test_missing_license_and_duplicate_key_are_clear_errors(self):
        with self.assertRaisesRegex(MarkdownParseError, "license"):
            parse_markdown(self.write("# 标题\n正文\n"))
        with self.assertRaisesRegex(MarkdownParseError, "duplicate"):
            parse_markdown(self.write(document("doc_id: duplicate\n")))

    def test_invalid_effective_dates_are_rejected(self):
        original = 'effective_date: "2024-03-01"'
        valid = parse_markdown(self.write(document().replace(original, 'effective_date: "2024-02-29"'), name="valid.md"))
        self.assertEqual(valid[0].effective_date, "2024-02-29")
        for value in ("2024-02-30", "2024-3-1", "not-a-date"):
            with self.subTest(value=value):
                invalid = document().replace(original, f'effective_date: "{value}"')
                with self.assertRaisesRegex(MarkdownParseError, "effective_date"):
                    parse_markdown(self.write(invalid, name=f"{value}.md"))

    def test_front_matter_is_only_flat_declared_subset(self):
        with self.assertRaisesRegex(MarkdownParseError, "flat"):
            parse_markdown(self.write(FRONT))

    def test_fenced_headings_and_duplicate_anchors(self):
        text = document().replace("第二段。", "第二段。\n```md\n# 不是标题\n```\n## 第一部分\n重复标题内容。")
        units = parse_markdown(self.write(text))
        self.assertEqual(len(units), 4)
        self.assertTrue(any("# 不是标题" in item.text for item in units))
        self.assertEqual(units[-1].anchor, "第一部分-2")

    def test_cross_document_duplicate_unit_ids_rejected(self):
        path = self.write(document())
        with self.assertRaisesRegex(MarkdownParseError, "duplicate unit_id"):
            parse_documents([path, path])


if __name__ == "__main__":
    unittest.main()
