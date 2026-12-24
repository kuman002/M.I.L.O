import base64
import hashlib
import hmac
import os
import time
from array import array
from abc import ABC, abstractmethod

import pywintypes
import win32crypt
from cryptography.fernet import Fernet, InvalidToken

BASE_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
KEY_FILE = os.path.join(BASE_DIR, "assets", ".vault_key")
KEY_MAGIC = b"MILOKEY1"  # locked by Windows; a key file without it is the readable format from before phase A5
RECOVERY_MAGIC = b"MILOREC1"
SCRYPT_N = 2**17  # about 128 MB and well under a second; part of the recovery and backup file formats
MIN_PASSPHRASE = 12


class KeyUnreadable(Exception):
    """The vault key cannot be opened or protected. The message says why."""


def _load_env_file(base_dir: str) -> None:
    env_path = os.path.join(base_dir, ".env")
    if not os.path.exists(env_path):
        return

    try:
        with open(env_path, "r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                key, value = line.split("=", 1)
                key = key.strip()
                value = value.strip().strip('"').strip("'")
                if key and key not in os.environ:
                    os.environ[key] = value
    except OSError:
        return


def passphrase_cipher(passphrase: str, salt: bytes) -> Fernet:
    key = hashlib.scrypt(passphrase.encode(), salt=salt, n=SCRYPT_N, r=8, p=1, maxmem=2**28, dklen=32)
    return Fernet(base64.urlsafe_b64encode(key))


def _replace_file(path: str, content: bytes) -> None:
    """The old file stays complete until the new one is on the drive."""
    with open(f"{path}.new", "wb") as f:
        f.write(content)
        f.flush()
        os.fsync(f.fileno())
    os.replace(f"{path}.new", path)


def lock_key(key: bytes) -> bytes:
    """File content that only this Windows account can open."""
    try:
        blob = win32crypt.CryptProtectData(key, "MILO vault key", None, None, None, 1)  # 1: never show a dialog
    except pywintypes.error as e:
        raise KeyUnreadable(f"Windows could not lock the vault key: {e}") from e
    if _unlock(blob) != key:
        raise KeyUnreadable("The locked vault key could not be read back.")
    return KEY_MAGIC + blob


def _unlock(blob: bytes) -> bytes:
    try:
        return win32crypt.CryptUnprotectData(blob, None, None, None, 1)[1]
    except pywintypes.error as e:
        raise KeyUnreadable("This Windows account cannot open the vault key.") from e


def read_key_file(path) -> bytes:
    try:
        with open(path, "rb") as f:
            content = f.read()
    except OSError as e:
        raise KeyUnreadable(f"The vault key is missing or cannot be read ({path}).") from e
    key = _unlock(content[len(KEY_MAGIC):]) if content.startswith(KEY_MAGIC) else content
    try:
        Fernet(key)
    except ValueError:
        raise KeyUnreadable("The vault key is not a valid key.") from None
    return key


def environment_key() -> bytes:
    _load_env_file(BASE_DIR)
    return os.getenv("VAULT_MASTER_KEY", "").strip().encode("utf-8")


def load_key() -> bytes:
    return environment_key() or read_key_file(KEY_FILE)


def key_is_locked() -> bool:
    with open(KEY_FILE, "rb") as f:
        return f.read().startswith(KEY_MAGIC)


def write_key(key: bytes, path=None) -> None:
    _replace_file(path or KEY_FILE, lock_key(key))


def write_readable_key(key: bytes) -> None:
    """Only for a new key without a recovery passphrase. A locked one could be lost with the Windows account."""
    _replace_file(KEY_FILE, key)


def recovery_file(key_path=None) -> str:
    return f"{key_path or KEY_FILE}_recovery"


def seal_recovery(passphrase: str, key: bytes) -> bytes:
    """Magic, salt, SHA-256 of the key (random, so the hash reveals nothing), then the encrypted key."""
    salt = os.urandom(16)
    return RECOVERY_MAGIC + salt + hashlib.sha256(key).digest() + passphrase_cipher(passphrase, salt).encrypt(key)


def write_recovery(passphrase: str, key: bytes, key_path=None) -> None:
    _replace_file(recovery_file(key_path), seal_recovery(passphrase, key))
    if read_recovery(passphrase, key_path) != key:
        raise KeyUnreadable("The recovery copy could not be read back.")


def read_recovery(passphrase: str, key_path=None) -> bytes:
    try:
        with open(recovery_file(key_path), "rb") as f:
            content = f.read()
        if not content.startswith(RECOVERY_MAGIC):
            raise InvalidToken
        return passphrase_cipher(passphrase, content[8:24]).decrypt(content[56:])
    except OSError as e:
        raise KeyUnreadable("The recovery copy is missing or cannot be read.") from e
    except InvalidToken:
        raise KeyUnreadable("Wrong passphrase, or the recovery copy is damaged.") from None


def recovery_matches(key: bytes) -> bool:
    try:
        with open(recovery_file(), "rb") as f:
            content = f.read()
    except OSError:
        return False
    return content.startswith(RECOVERY_MAGIC) and content[24:56] == hashlib.sha256(key).digest()


class DataVault:
    def __init__(self, key_file: str = None):
        self.key_file = key_file or KEY_FILE
        os.makedirs(os.path.dirname(self.key_file), exist_ok=True)
        self.key = environment_key()
        if not self.key and not os.path.exists(self.key_file):
            self.key = Fernet.generate_key()
            write_key(self.key, self.key_file)
        self.key = self.key or read_key_file(self.key_file)
        self._fernet = Fernet(self.key)

    def encrypt(self, plain_text: str) -> str:
        return self._fernet.encrypt(plain_text.encode("utf-8")).decode("utf-8")

    def decrypt(self, cipher_text: str) -> str:
        return self._fernet.decrypt(cipher_text.encode("utf-8")).decode("utf-8")


class PinManager:
    def __init__(self, pin_file: str = None, salt_file: str = None):
        base_dir = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
        if pin_file is None:
            pin_file = os.path.join(base_dir, "assets", ".pin_hash")
        if salt_file is None:
            salt_file = os.path.join(base_dir, "assets", ".pin_salt")
        self.pin_file = pin_file
        self.salt_file = salt_file
        os.makedirs(os.path.dirname(self.pin_file), exist_ok=True)

    def has_pin(self) -> bool:
        """False for a damaged file too, so the recovery passphrase can replace it."""
        try:
            self._load()
        except (OSError, ValueError):
            return False
        return os.path.exists(self.salt_file)

    def set_pin(self, pin: str) -> None:
        salt = os.urandom(16)
        _replace_file(self.salt_file, base64.b64encode(salt))
        self._save(self._hash_pin(pin, salt), 0, 0)

    def _save(self, pin_hash: bytes, wrong: int, locked_until: int) -> None:
        # In one file, so deleting the count also deletes the PIN. Someone who can edit this file can still reset it.
        _replace_file(self.pin_file, base64.b64encode(pin_hash) + f" {wrong} {locked_until}".encode())

    def _load(self) -> tuple[bytes, int, int]:
        """PIN hash, wrong PINs since the last right one, and the time until which no PIN is accepted."""
        with open(self.pin_file, "rb") as f:
            pin_hash, *rest = f.read().split()
        wrong, locked_until = map(int, rest or (0, 0))  # files from before phase A5 hold only the hash
        return base64.b64decode(pin_hash), wrong, locked_until

    def attempts_left(self) -> int:
        try:
            return 3 - self._load()[1] % 3
        except (OSError, ValueError):
            return 3

    def seconds_locked(self) -> float:
        try:
            return max(0, self._load()[2] - time.time())
        except (OSError, ValueError):
            return 0

    def verify_pin(self, pin: str) -> bool:
        """Every third wrong PIN in a row locks MILO: 5 minutes, then 10, 20 and so on, up to a day."""
        try:
            with open(self.salt_file, "rb") as f:
                salt = base64.b64decode(f.read())
            stored_hash, wrong, _ = self._load()
        except (OSError, ValueError):
            return False
        if self.seconds_locked():
            return False

        if hmac.compare_digest(stored_hash, self._hash_pin(pin, salt)):
            if wrong:
                self._save(stored_hash, 0, 0)
            return True
        wrong += 1
        wait = 0 if wrong % 3 else min(300 * 2 ** (wrong // 3 - 1), 86400)
        self._save(stored_hash, wrong, int(time.time()) + wait if wait else 0)
        return False

    def _hash_pin(self, pin: str, salt: bytes) -> bytes:
        return hashlib.pbkdf2_hmac("sha256", pin.encode("utf-8"), salt, 200_000)


def capture_intruder(output_dir: str = None) -> str:
    try:
        import cv2
    except Exception:
        return ""

    base_dir = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
    if output_dir is None:
        output_dir = os.path.join(base_dir, "assets", ".intruder")
    os.makedirs(output_dir, exist_ok=True)

    cam = None
    result, image = False, None
    try:
        if os.name == "nt" and hasattr(cv2, "CAP_DSHOW"):
            cam = cv2.VideoCapture(0, cv2.CAP_DSHOW)
        else:
            cam = cv2.VideoCapture(0)

        if not cam or not cam.isOpened():
            return ""

        try:
            cam.set(cv2.CAP_PROP_BUFFERSIZE, 1)
        except Exception:
            pass

        for _ in range(6):
            result, image = cam.read()
            if result:
                break
            time.sleep(0.03)
    finally:
        if cam is not None:
            cam.release()

    if not result:
        return ""

    timestamp = time.strftime("%Y%m%d-%H%M%S")
    filepath = os.path.join(output_dir, f"intruder_{timestamp}.jpg")
    cv2.imwrite(filepath, image)
    return filepath


class BaseSpeakerVerifier(ABC):
    """Abstract interface for speaker verification providers."""

    def __init__(self, threshold: float = 0.7):
        self.threshold = threshold
        self.sample_rate = None
        self.frame_length = None

    @abstractmethod
    def is_available(self) -> bool:
        raise NotImplementedError

    @abstractmethod
    def get_unavailable_reason(self) -> str:
        raise NotImplementedError

    @abstractmethod
    def has_profile(self) -> bool:
        raise NotImplementedError

    @abstractmethod
    def verify_audio_bytes(self, pcm_bytes: bytes):
        raise NotImplementedError

    @abstractmethod
    def enroll_audio_bytes(self, pcm_bytes: bytes, include_feedback: bool = False):
        raise NotImplementedError


class EagleSpeakerVerifier(BaseSpeakerVerifier):
    def __init__(self, profile_path: str = None, access_key: str = None, threshold: float = 0.7):
        super().__init__(threshold=threshold)
        base_dir = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
        _load_env_file(base_dir)
        if profile_path is None:
            profile_path = os.path.join(base_dir, "assets", ".eagle_profile")
        self.profile_path = profile_path
        self._init_error = ""
        self._access_key = access_key or self._resolve_access_key()
        self._pveagle = None
        self._eagle = None
        self._profiler = None

        if not self._access_key:
            self._init_error = "Missing Picovoice access key in .env (PICOVOICE_ACCESS_KEY)."
            return

        try:
            import pveagle
        except Exception as e:
            self._init_error = f"Missing dependency: pveagle ({e})"
            return

        try:
            self._pveagle = pveagle
            profile = self._load_profile()
            # Backward + forward compatibility with different pveagle versions
            if hasattr(pveagle, "create_recognizer"):
                speaker_profile = None
                if profile:
                    try:
                        speaker_profile = pveagle.EagleProfile.from_bytes(profile)
                    except Exception:
                        speaker_profile = None

                if speaker_profile is not None:
                    self._eagle = pveagle.create_recognizer(
                        access_key=self._access_key,
                        speaker_profiles=[speaker_profile],
                    )
                else:
                    self._eagle = None

                self._profiler = pveagle.create_profiler(access_key=self._access_key)
            else:
                # Older API
                self._eagle = pveagle.create(access_key=self._access_key, speaker_profile=profile)
                self._profiler = pveagle.EagleProfiler(access_key=self._access_key)

            if self._eagle is not None:
                self.sample_rate = self._eagle.sample_rate
                self.frame_length = self._eagle.frame_length
            else:
                self.sample_rate = getattr(self._profiler, "sample_rate", 16000)
                self.frame_length = getattr(self._profiler, "frame_length", 512)
        except Exception as e:
            self._init_error = f"Failed to initialize Picovoice Eagle: {e}"
            self._pveagle = None
            self._eagle = None
            self._profiler = None
            self.sample_rate = None
            self.frame_length = None

    def _resolve_access_key(self) -> str:
        key_candidates = [
            "PICOVOICE_ACCESS_KEY",
            "PICOVOICE_API_KEY",
            "PV_ACCESS_KEY",
        ]
        for key_name in key_candidates:
            value = os.getenv(key_name, "").strip().strip('"').strip("'")
            if value:
                return value
        return ""

    def is_available(self) -> bool:
        return self._profiler is not None and self.sample_rate is not None and self.frame_length is not None

    def get_unavailable_reason(self) -> str:
        return self._init_error or "Voice biometrics is unavailable."

    def _load_profile(self):
        if not os.path.exists(self.profile_path):
            return None
        try:
            with open(self.profile_path, "rb") as f:
                return f.read()
        except OSError:
            return None

    def has_profile(self) -> bool:
        return os.path.exists(self.profile_path)

    def verify_audio_bytes(self, pcm_bytes: bytes) -> float:
        if not self.is_available() or not self.has_profile() or not pcm_bytes:
            return None

        if self._eagle is None:
            # lazily create recognizer from saved profile if profiler exists
            try:
                profile_bytes = self._load_profile()
                if not profile_bytes:
                    return None
                if hasattr(self._pveagle, "create_recognizer"):
                    profile_obj = self._pveagle.EagleProfile.from_bytes(profile_bytes)
                    self._eagle = self._pveagle.create_recognizer(
                        access_key=self._access_key,
                        speaker_profiles=[profile_obj],
                    )
                    self.sample_rate = self._eagle.sample_rate
                    self.frame_length = self._eagle.frame_length
                else:
                    self._eagle = self._pveagle.create(access_key=self._access_key, speaker_profile=profile_bytes)
                    self.sample_rate = self._eagle.sample_rate
                    self.frame_length = self._eagle.frame_length
            except Exception:
                return None

        scores = []
        for frame in self._iter_frames(pcm_bytes):
            out = self._eagle.process(frame)
            if isinstance(out, (list, tuple)):
                if out:
                    scores.append(float(out[0]))
            else:
                scores.append(float(out))

        if not scores:
            return None

        return sum(scores) / len(scores)

    def enroll_audio_bytes(self, pcm_bytes: bytes, include_feedback: bool = False):
        if not self.is_available() or not pcm_bytes:
            return (None, "") if include_feedback else None

        percent = 0.0
        last_feedback = ""
        for frame in self._iter_frames(pcm_bytes):
            enroll_result = self._profiler.enroll(frame)
            if isinstance(enroll_result, tuple):
                percent = float(enroll_result[0])
                if len(enroll_result) > 1 and enroll_result[1] is not None:
                    feedback_obj = enroll_result[1]
                    last_feedback = getattr(feedback_obj, "name", str(feedback_obj))
            else:
                percent = float(enroll_result)

            # Different Eagle versions can report progress in either 0..1 or 0..100.
            if 0.0 <= percent <= 1.0:
                percent *= 100.0

            if percent < 0.0:
                percent = 0.0
            elif percent > 100.0:
                percent = 100.0

            if percent >= 100:
                profile = self._profiler.export()
                if hasattr(profile, "to_bytes"):
                    profile_bytes = profile.to_bytes()
                else:
                    profile_bytes = profile

                os.makedirs(os.path.dirname(self.profile_path), exist_ok=True)
                with open(self.profile_path, "wb") as f:
                    f.write(profile_bytes)

                if self._eagle is not None and hasattr(self._eagle, "delete"):
                    self._eagle.delete()

                if hasattr(self._pveagle, "create_recognizer"):
                    profile_obj = self._pveagle.EagleProfile.from_bytes(profile_bytes)
                    self._eagle = self._pveagle.create_recognizer(
                        access_key=self._access_key,
                        speaker_profiles=[profile_obj],
                    )
                else:
                    self._eagle = self._pveagle.create(access_key=self._access_key, speaker_profile=profile_bytes)

                self.sample_rate = self._eagle.sample_rate
                self.frame_length = self._eagle.frame_length
                return (percent, last_feedback) if include_feedback else percent

            return (percent, last_feedback) if include_feedback else percent

    def _iter_frames(self, pcm_bytes: bytes):
        samples = array("h")
        samples.frombytes(pcm_bytes)
        frame_length = self.frame_length or 0
        if frame_length <= 0:
            return

        total = len(samples) - (len(samples) % frame_length)
        for offset in range(0, total, frame_length):
            frame = samples[offset:offset + frame_length]
            yield frame


class VoiceBiometrics(EagleSpeakerVerifier):
    """Backward-compatible alias for the previous biometrics class name."""
    pass
