import os
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from main import BroadcastApp, ContactList, MessageTemplate, Settings  # noqa: E402


class SettingsTest(unittest.TestCase):
    def test_missing_or_blank_url(self):
        self.assertIsNone(Settings.from_env({}))
        self.assertIsNone(Settings.from_env({"WA_BASE_URL": "  "}))

    def test_trailing_slash_removed(self):
        settings = Settings.from_env({"WA_BASE_URL": "https://example.test/"})
        self.assertEqual(settings.base_url, "https://example.test")


class ContactListTest(unittest.TestCase):
    def test_normalize(self):
        for raw in ("0812-345 678", "+62 812 345-678", "62812345678"):
            self.assertEqual(ContactList.normalize(raw), "62812345678")

    def test_load_skips_comments_and_blanks(self):
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "numbers.txt")
            with open(path, "w") as file:
                file.write("# comment\n\n  # indented\n0812 000\n-\n")
            self.assertEqual(ContactList(path).load(), ["62812000"])


@mock.patch("builtins.print")
@mock.patch("time.sleep")
class BroadcastAppTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.contacts = ContactList(os.path.join(folder.name, "numbers.txt"))
        self.template = MessageTemplate(os.path.join(folder.name, "message.txt"))
        self.sender = mock.Mock()
        self.app = BroadcastApp(
            Settings("https://example.test"), self.contacts, self.template, self.sender
        )

    def write_numbers(self):
        with open(self.contacts.path, "w") as file:
            file.write("0811\n0822\n")

    def test_first_run_creates_contacts_without_browser(self, sleep, _print):
        self.assertEqual(self.app.run(), 0)
        self.assertTrue(self.contacts.exists())
        self.sender.start.assert_not_called()

    def test_delays_and_close(self, sleep, _print):
        self.write_numbers()
        self.sender.send.side_effect = [True, False]
        with mock.patch("builtins.input"):
            self.app.run()
        self.assertEqual([c.args[0] for c in sleep.call_args_list], [6, 2, 5])
        self.sender.close.assert_called_once()

    def test_browser_closed_when_interrupted(self, sleep, _print):
        self.write_numbers()
        with mock.patch("builtins.input", side_effect=KeyboardInterrupt):
            with self.assertRaises(KeyboardInterrupt):
                self.app.run()
        self.sender.close.assert_called_once()


if __name__ == "__main__":
    unittest.main()
