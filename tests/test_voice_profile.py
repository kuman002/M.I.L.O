"""Voice profile: the owner is accepted, a stranger is rejected, and a reset needs the PIN (VOI-01 to VOI-03).

No microphone, access key or real voice. The fake SDK follows pveagle 2.0.1: recordings below
min_enroll_samples are refused, process() takes exactly one frame, and scores carry over until reset().
A "voice" is a constant sample value. This checks MILO's logic, not the accuracy of the real engine.
"""

import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock

import numpy as np
import pytest
import speech_recognition as sr
from PyQt5.QtWidgets import QInputDialog, QLabel, QMainWindow, QMessageBox

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

import gui.main_window as main_window  # noqa: E402
import voice.voice_recognition_optimized as voice_module  # noqa: E402
from core import security  # noqa: E402

OWNER, STRANGER, FRAME, RATE = 9000, 5000, 512, 16000


class FakeProfile:
    def __init__(self, content):
        self.content = content

    def to_bytes(self):
        return self.content

    from_bytes = classmethod(lambda cls, content: cls(content))


class FakeProfiler:
    sample_rate, min_enroll_samples, step = RATE, RATE, 13.0

    def __init__(self):
        self.reset()

    def reset(self):
        self.voice, self.percent = None, 0.0

    def enroll(self, pcm):
        if len(pcm) < self.min_enroll_samples:
            return self.percent, SimpleNamespace(name="AUDIO_TOO_SHORT")
        self.voice = self.voice or pcm[0]
        if pcm[0] != self.voice:
            return self.percent, SimpleNamespace(name="UNKNOWN_SPEAKER")
        self.percent = min(100.0, self.percent + self.step)
        return self.percent, SimpleNamespace(name="AUDIO_OK")

    def export(self):
        if self.percent < 100:
            raise RuntimeError("the profile is not ready")
        return FakeProfile(str(self.voice).encode())


class FakeEagle:
    sample_rate, frame_length = RATE, FRAME

    def __init__(self, profile):
        self.voice, self.deleted = int(profile.content), False  # damaged content raises, like the SDK
        self.reset()

    def reset(self):
        self.score = None

    def process(self, pcm):
        assert not self.deleted, "used after delete"
        assert len(pcm) == FRAME
        match = 0.95 if pcm[0] == self.voice else 0.05
        self.score = match if self.score is None else 0.999 * self.score + 0.001 * match
        return [self.score]

    def delete(self):
        self.deleted = True


@pytest.fixture
def profile_path(tmp_path, monkeypatch):
    monkeypatch.setattr(security, "_load_env_file", lambda base_dir: None)
    sdk = SimpleNamespace(
        EagleProfile=FakeProfile,
        create_profiler=lambda access_key: FakeProfiler(),
        create_recognizer=lambda access_key, speaker_profiles: FakeEagle(speaker_profiles[0]),
    )
    monkeypatch.setitem(sys.modules, "pveagle", sdk)
    return tmp_path / "assets" / ".eagle_profile"


def said_by(voice, seconds=4.2):
    return sr.AudioData(np.full(int(RATE * seconds), voice, dtype=np.int16).tobytes(), RATE, 2)


def recognizer_with(verifier):
    recognizer = voice_module.VoiceRecognizer.__new__(voice_module.VoiceRecognizer)
    recognizer.recognizer = MagicMock(energy_threshold=600)
    recognizer.voice_biometrics = verifier
    recognizer._enrollment_active = False
    return recognizer


@pytest.fixture
def recognizer(profile_path, monkeypatch):
    monkeypatch.setattr(voice_module.sr, "Microphone", MagicMock())
    return recognizer_with(security.EagleSpeakerVerifier(str(profile_path), access_key="synthetic"))


def enroll(recognizer, *voices):
    recognizer.recognizer.record.side_effect = [said_by(voice) for voice in voices] * 60
    return recognizer.enroll_speaker_profile()


def restarted(profile_path, access_key="synthetic"):
    return recognizer_with(security.EagleSpeakerVerifier(str(profile_path), access_key=access_key))


def test_owner_is_accepted_and_a_stranger_rejected_also_after_a_restart(recognizer, profile_path):
    assert recognizer._verify_speaker(said_by(STRANGER))  # no profile yet
    ok, message = enroll(recognizer, OWNER)
    assert ok, message
    for current in (recognizer, restarted(profile_path)):
        assert current._verify_speaker(said_by(OWNER))
        assert not current._verify_speaker(said_by(STRANGER)), "the owner's score must not carry over"
        assert current._verify_speaker(said_by(OWNER))


def test_progress_below_one_percent_is_not_read_as_a_fraction(recognizer, monkeypatch):
    monkeypatch.setattr(FakeProfiler, "step", 1.0)
    assert recognizer.voice_biometrics.enroll_audio_bytes(said_by(OWNER).get_raw_data()) == 1.0


def test_enrollment_without_progress_stops_and_keeps_the_old_profile(recognizer, profile_path):
    assert enroll(recognizer, OWNER)[0]
    saved = profile_path.read_bytes()
    ok, message = enroll(recognizer, STRANGER, OWNER, OWNER, OWNER, OWNER, OWNER, OWNER, OWNER, OWNER, OWNER, OWNER)
    assert not ok and "UNKNOWN_SPEAKER" in message
    assert recognizer.recognizer.record.call_count < 40
    assert profile_path.read_bytes() == saved and recognizer._verify_speaker(said_by(OWNER))


def test_enrollment_can_replace_the_profile(recognizer):
    assert enroll(recognizer, OWNER)[0] and enroll(recognizer, STRANGER)[0]
    assert recognizer._verify_speaker(said_by(STRANGER)) and not recognizer._verify_speaker(said_by(OWNER))


def test_new_profile_the_sdk_cannot_open_does_not_replace_the_old_one(recognizer, profile_path, monkeypatch):
    assert enroll(recognizer, OWNER)[0]
    monkeypatch.setattr(sys.modules["pveagle"], "create_recognizer", MagicMock(side_effect=RuntimeError("limit")))
    assert not enroll(recognizer, STRANGER)[0]
    assert profile_path.read_bytes() == str(OWNER).encode() and recognizer._verify_speaker(said_by(OWNER))


@pytest.mark.parametrize("problem", ["damaged", "empty", "no access key", "no sdk", "too short", "nan"])
def test_everyone_is_rejected_when_the_check_fails_until_the_profile_is_removed(
    recognizer, profile_path, monkeypatch, problem
):
    assert enroll(recognizer, OWNER)[0]
    audio, key = said_by(OWNER), "synthetic"
    if problem in ("damaged", "empty"):
        profile_path.write_bytes(b"" if problem == "empty" else b"damaged")
    elif problem == "no access key":
        key = ""
        for name in ("PICOVOICE_ACCESS_KEY", "PICOVOICE_API_KEY", "PV_ACCESS_KEY"):
            monkeypatch.delenv(name, raising=False)
    elif problem == "no sdk":
        monkeypatch.setitem(sys.modules, "pveagle", None)
    elif problem == "too short":
        audio = said_by(OWNER, seconds=0.01)
    else:
        monkeypatch.setattr(FakeEagle, "process", lambda self, pcm: [float("nan")])
    current = restarted(profile_path, key)
    assert not current._verify_speaker(audio)
    current.voice_biometrics.delete_profile()
    assert not profile_path.exists() and current._verify_speaker(audio)
    if problem == "damaged":
        assert enroll(current, OWNER)[0]


def test_rejected_speech_is_not_transcribed_and_the_user_is_told(recognizer):
    assert enroll(recognizer, OWNER)[0]
    recognizer.is_listening, recognizer._last_calibration_ts = True, 0
    recognizer._stop_event = voice_module.threading.Event()
    recognizer.listen_timeout_bg = recognizer.listen_phrase_time_limit = 1
    recognizer.recognizer.listen.side_effect = [said_by(STRANGER), said_by(OWNER)]
    recognizer.transcribe_audio_memory = MagicMock(return_value={"success": True, "text": "check my balance"})
    heard, told = [], []
    recognizer.on_rejected = told.append

    def callback(text):
        heard.append(text)
        recognizer.stop_listening()

    recognizer._listen_loop(callback)
    assert heard == ["check my balance"] and recognizer.transcribe_audio_memory.call_count == 1
    assert len(told) == 1 and "Enroll Voice" in told[0]


# The window


@pytest.fixture
def window(qtbot, recognizer, tmp_path, monkeypatch):
    opened = main_window.MainWindow.__new__(main_window.MainWindow)
    QMainWindow.__init__(opened)
    qtbot.addWidget(opened)
    opened.pin_manager = security.PinManager(str(tmp_path / "hash"), str(tmp_path / "salt"))
    opened.pin_manager.set_pin("1357")
    opened.voice_recognizer, opened.status_label, opened.is_listening = recognizer, QLabel(), False
    opened.db = opened.tts = None
    opened.closeEvent = lambda event: event.accept()
    recognizer.is_available = lambda: True
    recognizer.run_pre_enrollment_diagnostics = lambda duration: {"ok": True}
    for box in ("information", "warning", "critical"):
        monkeypatch.setattr(QMessageBox, box, lambda *args, **kwargs: None)
    monkeypatch.setattr(main_window, "capture_intruder", lambda: None)
    return opened


def click(window, monkeypatch, pin, action):
    monkeypatch.setattr(QInputDialog, "getText", lambda *args: (pin or "", pin is not None))
    monkeypatch.setattr(window, "_ask_profile_action", lambda: action)
    window.enroll_voice_profile()


@pytest.mark.parametrize("action", ["remove", "replace"])
@pytest.mark.parametrize("pin", [None, "9999"])
def test_profile_cannot_be_changed_without_the_pin(window, recognizer, profile_path, monkeypatch, action, pin):
    assert enroll(recognizer, OWNER)[0]
    recognizer.recognizer.record.side_effect = [said_by(STRANGER)] * 60
    click(window, monkeypatch, pin, action)
    assert profile_path.read_bytes() == str(OWNER).encode()


def test_profile_can_be_kept_replaced_and_removed_with_the_pin(window, recognizer, profile_path, monkeypatch):
    recognizer.recognizer.record.side_effect = [said_by(OWNER)] * 60
    click(window, monkeypatch, None, None)  # the first enrollment needs no PIN
    assert profile_path.read_bytes() == str(OWNER).encode()
    recognizer.recognizer.record.side_effect = [said_by(STRANGER)] * 60
    click(window, monkeypatch, "1357", None)
    assert profile_path.read_bytes() == str(OWNER).encode()
    click(window, monkeypatch, "1357", "replace")
    assert profile_path.read_bytes() == str(STRANGER).encode()
    recognizer.is_available = lambda: False  # removing works without the speech model
    click(window, monkeypatch, "1357", "remove")
    assert not profile_path.exists()


def test_profile_that_cannot_be_removed_stays_in_force(window, recognizer, profile_path, monkeypatch):
    assert enroll(recognizer, OWNER)[0]
    said = []
    monkeypatch.setattr(QMessageBox, "warning", lambda *args: said.append(args[2]))
    monkeypatch.setattr(security.os, "remove", MagicMock(side_effect=PermissionError("in use")))
    click(window, monkeypatch, "1357", "remove")
    assert "in use" in said[0]
    assert recognizer._verify_speaker(said_by(OWNER)) and not recognizer._verify_speaker(said_by(STRANGER))
