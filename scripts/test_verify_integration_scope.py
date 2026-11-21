import unittest

from verify_integration_scope import is_exportable


class ScopeTests(unittest.TestCase):
    def test_b_modules_and_runtime_tests_allowed(self):
        for path in (
            "core/pyproject.toml",
            "core/app/main.py",
            "core/tests/test_api.py",
            "frontend/src/features/chat/ChatPage.tsx",
            "frontend/src/features/chat/chat.css",
            "backend/src/main/java/com/haksapick/chat/ChatController.java",
            "backend/src/test/java/com/haksapick/chat/ChatControllerTest.java",
        ):
            with self.subTest(path=path):
                self.assertTrue(is_exportable(path))

    def test_docs_quality_and_main_team_files_blocked(self):
        for path in (
            "docs/PRD.md",
            "docs/B_MODULE_ARCHITECTURE.md",
            "quality/checks/verify.py",
            ".github/workflows/quality-gate.yml",
            "core/README.md",
            "README.md",
            "frontend/src/App.tsx",
            "frontend/src/pages/PreferencesPage.tsx",
            "frontend/src/styles.css",
            "frontend/src/pages/NotificationsPage.tsx",
            "backend/src/main/java/com/haksapick/notice/NoticeController.java",
            "../core/app/main.py",
            "core/app/../../docs/readme.md",
            "/tmp/core/app/main.py",
            "core\\app\\main.py",
            "core/app/bad.txt",
        ):
            with self.subTest(path=path):
                self.assertFalse(is_exportable(path))


if __name__ == "__main__":
    unittest.main()
