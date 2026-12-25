"""Send one text message to a list of contacts through the web client."""

import os
import time
import urllib.parse
from dataclasses import dataclass
from typing import List, Mapping, Optional


@dataclass(frozen=True)
class Settings:
    """Configuration for one broadcast run."""

    base_url: str
    contacts_file: str = "nomor_kontak.txt"
    message_file: str = "pesan.txt"
    wait_timeout: int = 30
    delay_before_send: float = 1
    delay_after_send: float = 6
    delay_after_failure: float = 2
    delay_before_close: float = 5

    @classmethod
    def from_env(cls, env: Mapping[str, str]) -> Optional["Settings"]:
        """Return settings, or None when WA_BASE_URL is missing or blank."""
        base_url = env.get("WA_BASE_URL")
        if not base_url or not base_url.strip():
            return None
        return cls(base_url=base_url.rstrip("/"))


class ContactList:
    """Phone numbers read from a text file."""

    TEMPLATE = (
        "# Masukkan nomor di sini, satu nomor per baris\n"
        "# Contoh: 08123456789 atau 628123456789\n"
    )

    def __init__(self, path: str) -> None:
        self.path = path

    @staticmethod
    def normalize(number: str) -> str:
        """Strip spaces and dashes and convert to the international format."""
        number = "".join(number.split()).replace("-", "")
        if number.startswith("+"):
            return number[1:]
        if number.startswith("0"):
            return "62" + number[1:]
        return number

    def exists(self) -> bool:
        return os.path.exists(self.path)

    def create_template(self) -> None:
        with open(self.path, "w") as file:
            file.write(self.TEMPLATE)

    def load(self) -> List[str]:
        """Return normalised numbers, skipping blank lines and comments."""
        numbers = []
        with open(self.path, "r") as file:
            for line in file:
                line = line.strip()
                if not line or line.startswith("#"):
                    continue
                number = self.normalize(line)
                if number:
                    numbers.append(number)
        return numbers


class MessageTemplate:
    """The broadcast message read from a text file."""

    DEFAULT = "Halo! Ini adalah pesan otomatis dari WhatsApp Broadcast Tool."

    def __init__(self, path: str) -> None:
        self.path = path

    def ensure_exists(self) -> bool:
        """Create the default message file if missing; True when it was created."""
        if os.path.exists(self.path):
            return False
        with open(self.path, "w", encoding="utf-8") as file:
            file.write(self.DEFAULT)
        return True

    def load(self) -> str:
        with open(self.path, "r", encoding="utf-8") as file:
            return file.read()


class WhatsAppSender:
    """Drives Chrome with Selenium to send messages."""

    SEND_BUTTON_XPATH = '//span[@data-icon="send"]'

    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self._driver = None
        self._wait = None

    def start(self) -> None:
        from selenium import webdriver
        from selenium.webdriver.chrome.service import Service
        from selenium.webdriver.support.ui import WebDriverWait
        from webdriver_manager.chrome import ChromeDriverManager

        options = webdriver.ChromeOptions()
        options.add_argument("--no-sandbox")
        options.add_argument("--disable-dev-shm-usage")
        # Optional: simpan session agar tidak perlu scan QR setiap kali (butuh path profile)
        # options.add_argument("--user-data-dir=./user_data")

        self._driver = webdriver.Chrome(
            service=Service(ChromeDriverManager().install()), options=options
        )
        self._wait = WebDriverWait(self._driver, self.settings.wait_timeout)

    def open_home(self) -> None:
        self._driver.get(self.settings.base_url)

    def send(self, number: str, message: str) -> bool:
        """Open the chat and click send; False when the message could not be sent."""
        from selenium.webdriver.common.by import By
        from selenium.webdriver.support import expected_conditions as EC

        text = urllib.parse.quote(message)
        self._driver.get(f"{self.settings.base_url}/send?phone={number}&text={text}")
        try:
            send_button = self._wait.until(
                EC.element_to_be_clickable((By.XPATH, self.SEND_BUTTON_XPATH))
            )
            time.sleep(self.settings.delay_before_send)  # Jeda natural
            send_button.click()
        except Exception:
            return False
        return True

    def close(self) -> None:
        if self._driver is not None:
            self._driver.quit()
            self._driver = None


class BroadcastApp:
    """Coordinates loading the input files and sending the messages."""

    def __init__(
        self,
        settings: Settings,
        contacts: ContactList,
        template: MessageTemplate,
        sender: WhatsAppSender,
    ) -> None:
        self.settings = settings
        self.contacts = contacts
        self.template = template
        self.sender = sender

    def run(self) -> int:
        if not self.contacts.exists():
            self.contacts.create_template()
            print(f"📝 File '{self.contacts.path}' telah dibuat. Silakan isi daftar nomor kontak di sana.")
            return 0

        numbers = self.contacts.load()
        if not numbers:
            print(f"⚠️ Tidak ada nomor kontak yang ditemukan di '{self.contacts.path}'.")
            return 0
        print(f"✅ Berhasil memuat {len(numbers)} nomor.")

        if self.template.ensure_exists():
            print(f"📝 File '{self.template.path}' telah dibuat dengan pesan default.")
        message = self.template.load()
        if not message.strip():
            print(f"⚠️ Pesan di '{self.template.path}' kosong.")
            return 0

        self._broadcast(numbers, message)
        return 0

    def _broadcast(self, numbers: List[str], message: str) -> None:
        print("⚙️ Membuka Browser...")
        try:
            self.sender.start()
            self.sender.open_home()
            print("Scan the QR code when prompted, then return here.")
            input("Press Enter here once you are logged in and the chat list is visible...")

            print("🚀 Memulai pengiriman satu per satu...")
            for number in numbers:
                self._send_one(number, message)

            print("🏁 Selesai! Browser akan tertutup dalam 5 detik.")
            time.sleep(self.settings.delay_before_close)
        finally:
            self.sender.close()

    def _send_one(self, number: str, message: str) -> None:
        try:
            print(f"🔄 Memproses ke: {number}")
            if self.sender.send(number, message):
                print(f"✅ Terkirim ke {number}")
                time.sleep(self.settings.delay_after_send)  # Jeda anti-ban
            else:
                print(f"⚠️ Gagal mengirim ke {number}. Mungkin nomor tidak terdaftar atau koneksi lambat.")
                time.sleep(self.settings.delay_after_failure)
        except Exception as e:
            print(f"❌ Error sistem pada {number}: {e}")


def main() -> int:
    from dotenv import load_dotenv

    load_dotenv()
    settings = Settings.from_env(os.environ)
    if settings is None:
        print("Set WA_BASE_URL in your .env file. See .env.example.")
        return 1
    app = BroadcastApp(
        settings,
        ContactList(settings.contacts_file),
        MessageTemplate(settings.message_file),
        WhatsAppSender(settings),
    )
    return app.run()


if __name__ == "__main__":
    raise SystemExit(main())
