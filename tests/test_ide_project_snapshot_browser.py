"""Exercise candidate search against a real authenticated localhost IDE."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[1]


class ProjectSnapshotBrowserTest(unittest.TestCase):
    def test_candidate_verification_refresh_and_strict_replacement(self):
        with tempfile.TemporaryDirectory() as directory:
            directory = str(Path(directory).resolve())
            note = Path(directory) / "note.txt"
            note.write_bytes(b"alpha\n")
            with subprocess.Popen(
                [sys.executable, "-B", str(ROOT / "nol.py"), "ide", directory,
                 "--no-browser", "--port", "0"],
                stdout=subprocess.PIPE, text=True, encoding="utf-8",
            ) as server:
                try:
                    self.exercise(json.loads(server.stdout.readline()), note)
                finally:
                    server.terminate()
                    server.wait(timeout=10)

    def exercise(self, launch, note):
        base = launch["url"]
        self.assertTrue(base.startswith("http://127.0.0.1:"))
        errors, external, dialogs = [], [], []
        with sync_playwright() as playwright:
            options = {"headless": True, "args": ["--disable-background-networking", "--disable-sync"]}
            chrome = Path(os.environ.get("NOL_CHROMIUM", r"C:\Program Files\Google\Chrome\Application\chrome.exe"))
            if chrome.is_file():
                options["executable_path"] = str(chrome)
            browser = playwright.chromium.launch(**options)
            page = browser.new_page()

            def local_only(route):
                if route.request.url.startswith(base + "/"):
                    route.continue_()
                else:
                    external.append(route.request.url)
                    route.abort()

            def confirm(dialog):
                dialogs.append(dialog.message)
                if len(dialogs) == 1:
                    dialog.dismiss()
                else:
                    dialog.accept()

            page.route("**/*", local_only)
            page.on("pageerror", lambda error: errors.append(str(error)))
            page.on("dialog", confirm)
            page.goto(launch["launch_url"])
            page.locator("#open-workspace").click()
            host = page.locator("#project-tools-host")
            host.locator("summary").click()

            def button(name):
                return host.get_by_role("button", name=name, exact=True)

            candidates = host.get_by_label("Snapshot candidates")
            active_file = page.locator("#active-file")
            initial_file = active_file.inner_text()
            build = button("Build snapshot")
            warm = button("Search snapshot candidates")
            build.click()
            expect(warm).to_be_disabled()
            self.assertIn("no snapshot persistence", dialogs[0])
            build.click()
            expect(host).to_contain_text("Snapshot v1")
            expect(host).to_contain_text("freshness unknown")
            host.get_by_label("Search query").fill("alpha")
            warm.click()
            hit = candidates.get_by_role("button", name="note.txt:1:1", exact=True)
            expect(hit).to_be_visible()

            note.write_bytes(b"prefix\nalpha\n")
            hit.click()
            expect(host).to_contain_text("HOLD — source_changed")
            expect(active_file).to_have_text(initial_file)

            host.get_by_label("Changed files (comma separated)").fill("note.txt")
            button("Refresh changed files").click()
            expect(host).to_contain_text("Snapshot refreshed")
            warm.click()
            candidates.get_by_role("button", name="note.txt:2:1", exact=True).click()
            expect(active_file).to_contain_text("note.txt")

            host.get_by_label("Replacement").fill("beta")
            button("Preview replacement").click()
            expect(host.get_by_label("Proposed changes")).to_contain_text("beta")
            self.assertEqual(note.read_bytes(), b"prefix\nalpha\n")
            button("Apply preview").click()
            expect(button("Undo applied plan")).to_be_enabled()
            self.assertEqual(note.read_bytes(), b"prefix\nbeta\n")
            button("Clear snapshot").click()
            expect(host).to_contain_text("Snapshot cleared")
            expect(warm).to_be_disabled()
            expect(candidates.get_by_role("button")).to_have_count(0)
            self.assertFalse(errors, errors)
            self.assertFalse(external, external)
            browser.close()


if __name__ == "__main__":
    unittest.main()
