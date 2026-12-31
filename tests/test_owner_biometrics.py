"""Owner biometrics + mode-switch phrases (bridge records 12-13).

Covers: camera-first challenges (single-use, expiring), face enroll/verify with
liveness motion, voice-degree training («تمام صوتك معروف ومميز جدا»), the
«وضع المالك»/«وضع مستخدم» phrase detector (typed or voice-transcribed),
Telegram owner-reset gating behind the camera, and safe GROQ/GEMINI key
detection (configured booleans only — values never exposed).
"""

from __future__ import annotations

import base64
import io
import json
import math
import os
import sqlite3
import struct
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
import wave
from pathlib import Path
from unittest import mock

import zimil.core.config as config
from zimil.ops.auth import AuthStore
from zimil.voice.owner_biometrics import FaceProfileStore
from zimil.voice.voice_guard import VALID_MOODS, VoiceProfileStore


def _frame(cx: float = 24, cy: float = 22, invert: bool = False) -> dict:
    px = []
    for y in range(48):
        for x in range(48):
            v = 0.25 + 0.3 * (x / 48) + 0.15 * (y / 48)
            v += 0.45 * math.exp(-(((x - cx) ** 2 + (y - cy) ** 2) / 120.0))
            if invert:
                v = 1.0 - v
            px.append(round(max(0.0, min(1.0, v)), 4))
    return {"w": 48, "h": 48, "pixels": px}


def _feats(f0: float = 130.0, band: float = 8.0) -> dict:
    return {
        "f0_hz": f0, "zcr": 0.08, "rms": 0.2, "centroid_hz": 900.0,
        "bands": [band] * 12, "syllables_per_sec": 3.4, "duration_s": 2.5,
    }


def _sine_wav(freq: float = 130.0, amp: float = 0.35, sr: int = 8000, secs: float = 1.0) -> bytes:
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1); wf.setsampwidth(2); wf.setframerate(sr)
        frames = [int(max(-32767, min(32767, amp * 32767 * math.sin(2 * math.pi * freq * i / sr)))) for i in range(int(sr * secs))]
        wf.writeframes(struct.pack(f"<{len(frames)}h", *frames))
    return buf.getvalue()


def _wav_tone(freq: float = 220.0, seconds: float = 2.0, sr: int = 16000) -> bytes:
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        frames = b"".join(
            struct.pack("<h", int(12000 * math.sin(2 * math.pi * freq * i / sr)))
            for i in range(int(sr * seconds))
        )
        wf.writeframes(frames)
    return buf.getvalue()


class TestVoiceTrainingDegrees(unittest.TestCase):
    def test_ready_only_after_all_five_degrees(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            store = VoiceProfileStore(Path(td) / "v.sqlite3")
            st = store.training_status("owner-x")
            self.assertFalse(st["ready"])
            self.assertEqual(st["missing_moods"], list(VALID_MOODS))
            for mood in VALID_MOODS[:-1]:
                store.enroll(_feats(), mood=mood, owner_id="owner-x")
                self.assertFalse(store.training_status("owner-x")["ready"])
            store.enroll(_feats(), mood=VALID_MOODS[-1], owner_id="owner-x")
            st = store.training_status("owner-x")
            self.assertTrue(st["ready"])
            self.assertEqual(st["message"], "تمام صوتك معروف ومميز جدا ✅")
            store.clear_owner("owner-x")
            self.assertFalse(store.training_status("owner-x")["ready"])


class TestFaceStoreAndChallenges(unittest.TestCase):
    def test_enroll_verify_motion_and_stranger(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            db = Path(td) / "f.sqlite3"
            store = FaceProfileStore(db)
            self.assertFalse(store.has_face("o1"))
            res = store.verify_face("o1", [_frame(25), _frame(27)])
            self.assertFalse(res["enrolled"])
            store.enroll_face("o1", [_frame(24), _frame(26)])
            self.assertTrue(store.has_face("o1"))
            ok = store.verify_face("o1", [_frame(25), _frame(27)])
            self.assertTrue(ok["matched"], ok)
            self.assertTrue(ok["move_ok"])
            still = store.verify_face("o1", [_frame(25), _frame(25)])
            self.assertFalse(still["matched"])
            self.assertFalse(still["move_ok"])
            stranger = store.verify_face("o1", [_frame(24, invert=True), _frame(26, invert=True)])
            self.assertFalse(stranger["matched"])
            # A swapped-in second frame (photo/video splice) fails the per-frame bar.
            mixed = store.verify_face("o1", [_frame(25), _frame(24, invert=True)])
            self.assertFalse(mixed["matched"])
            self.assertLess(mixed["min_frame_score"], 0.66)
            # Record 16: a stranger crossing ONE of four frames must not fail
            # the real owner — good majority (3/4) + motion between good frames.
            crossing = store.verify_face(
                "o1", [_frame(25), _frame(27), _frame(24, invert=True), _frame(26)]
            )
            self.assertTrue(crossing["matched"], crossing)
            self.assertEqual(crossing["good_frames"], 3)
            # ...but a swapped MAJORITY (2 good of 4) still fails.
            spliced = store.verify_face(
                "o1", [_frame(25), _frame(24, invert=True), _frame(26, invert=True), _frame(27)]
            )
            self.assertFalse(spliced["matched"], spliced)
            # Reference vectors are never exposed by the metadata listing.
            self.assertNotIn("embedding_json", str(store.list_faces("o1")))

    def test_challenge_lifecycle_expiry_and_single_use(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            db = Path(td) / "c.sqlite3"
            store = FaceProfileStore(db)
            chal = store.create_challenge("o1", "owner_on")
            got = store.get_challenge(chal["token"])
            self.assertIsNotNone(got)
            self.assertEqual(got["action"], "owner_on")
            self.assertFalse(got["face_ok"])
            self.assertTrue(store.mark_face(chal["token"], 0.95))
            self.assertTrue(store.get_challenge(chal["token"])["face_ok"])
            self.assertTrue(store.consume(chal["token"]))
            self.assertTrue(store.get_challenge(chal["token"])["consumed"])
            self.assertFalse(store.consume(chal["token"]))
            chal2 = store.create_challenge("o1", "owner_on")
            with sqlite3.connect(str(db)) as conn:
                conn.execute("UPDATE biometric_challenges SET expires_at = 1")
                conn.commit()
            self.assertTrue(store.get_challenge(chal2["token"])["expired"])


    def test_face_embedder_deep_reference_gate(self) -> None:
        # Record 18: the device-computed FaceEmbedder vector is an ADDITIONAL
        # bar — applied only when enrollment AND probe both carry one.
        # Pixel-only devices keep today's decision (never weaker/locked out).
        with tempfile.TemporaryDirectory() as td:
            db = Path(td) / "f.sqlite3"
            store = FaceProfileStore(db)
            good = [_frame(24, 22), _frame(28, 23)]
            emb_a = [1.0] + [0.0] * 127
            emb_near = [0.98, 0.19] + [0.0] * 126
            emb_orth = [0.0, 1.0] + [0.0] * 126
            enr = store.enroll_face("o1", good, embedding=emb_a)
            self.assertTrue(enr["embedding_stored"])
            r1 = store.verify_face("o1", good, embedding=emb_near)
            self.assertTrue(r1["matched"], r1)
            self.assertTrue(r1["embedding_checked"])
            self.assertGreaterEqual(r1["embedding_score"], 0.9)
            # pixels pass but the deep vector is a stranger's → blocked
            r2 = store.verify_face("o1", good, embedding=emb_orth)
            self.assertFalse(r2["matched"], r2)
            self.assertTrue(r2["pixel_matched"])
            self.assertIn("العميقة", r2["note"])
            # legacy device (no vector): pixel-only decision, unchanged
            r3 = store.verify_face("o1", good)
            self.assertTrue(r3["matched"], r3)
            self.assertFalse(r3["embedding_checked"])
            # garbage vector ignored gracefully
            r4 = store.verify_face("o1", good, embedding="junk")
            self.assertTrue(r4["matched"], r4)
            # wipe removes deep refs as well; pixel-only re-enroll ignores probes
            store.wipe_owner("o1")
            store.enroll_face("o1", good)
            r5 = store.verify_face("o1", good, embedding=emb_orth)
            self.assertTrue(r5["matched"], r5)
            self.assertFalse(r5["embedding_checked"])


class TestFailureLockoutAndEmailCodes(unittest.TestCase):
    def test_failure_counters_and_email_code_lifecycle(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            store = FaceProfileStore(Path(td) / "x.sqlite3")
            chal = store.create_challenge("o1", "owner_on")
            self.assertEqual(store.bump_failure(chal["token"], "face"), 1)
            self.assertEqual(store.bump_failure(chal["token"], "face"), 2)
            self.assertEqual(store.bump_failure(chal["token"], "voice"), 1)
            code = store.create_email_code("o1", "owner@example.com")
            wrong = "000000" if code != "000000" else "111111"
            self.assertFalse(store.verify_email_code("o1", wrong))
            self.assertFalse(store.verify_email_code("o1", wrong))
            self.assertFalse(store.verify_email_code("o1", wrong))  # 3rd wrong kills it
            self.assertFalse(store.verify_email_code("o1", code))   # even the right code now fails
            code2 = store.create_email_code("o1", "owner@example.com")
            self.assertTrue(store.verify_email_code("o1", code2))
            self.assertFalse(store.verify_email_code("o1", code2))  # single-use

    def test_short_voice_samples_do_not_complete_training(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            store = VoiceProfileStore(Path(td) / "vs.sqlite3")
            short = _feats(); short["duration_s"] = 0.4
            for mood in VALID_MOODS:
                store.enroll(short, mood=mood, owner_id="o9")
            st = store.training_status("o9")
            self.assertFalse(st["ready"])
            self.assertEqual(sorted(st["short_moods"]), sorted(VALID_MOODS))
            for mood in VALID_MOODS:  # one real-length sample per degree fixes it
                store.enroll(_feats(), mood=mood, owner_id="o9")
            self.assertTrue(store.training_status("o9")["ready"])


class TestOwnerModePhrases(unittest.TestCase):
    def test_detector_on_off_and_ordinary_chat(self) -> None:
        from zimil.web.unified_commands import detect_owner_mode_phrase

        self.assertEqual(detect_owner_mode_phrase("وضع المالك"), "on")
        self.assertEqual(detect_owner_mode_phrase("يا زميل شغل وضع المالك"), "on")
        self.assertEqual(detect_owner_mode_phrase("بقولك يا زميل وضع المالك"), "on")
        self.assertEqual(detect_owner_mode_phrase("شغل وضع دووز"), "on")
        self.assertEqual(detect_owner_mode_phrase("dooz mode"), "on")
        self.assertEqual(detect_owner_mode_phrase("وضع مستخدم"), "off")
        self.assertEqual(detect_owner_mode_phrase("ارجع وضع مستخدم"), "off")
        self.assertEqual(detect_owner_mode_phrase("إلغاء وضع المالك"), "off")
        self.assertIsNone(detect_owner_mode_phrase("ايه اخبار الطقس النهارده في القاهره"))
        self.assertIsNone(detect_owner_mode_phrase("انا عايز اسال سؤال طويل شوية عن موضوع وضع المالك وطريقه عمله بالظبط كده"))
        # Record 15: the owner's exact activation + reset commands.
        self.assertEqual(detect_owner_mode_phrase("fahdooooz go"), "on")
        self.assertEqual(detect_owner_mode_phrase("اعاده تعيين وضع المالك"), "reset")
        self.assertEqual(detect_owner_mode_phrase("اعاده تعيين وضع دووز"), "reset")
        self.assertEqual(detect_owner_mode_phrase("اعاده تعيين fahdooooz go"), "reset")
        self.assertEqual(detect_owner_mode_phrase("يا زميل اعاده تعيين وضع المالك"), "reset")

    def test_unified_phrase_replies_by_channel(self) -> None:
        from zimil.web.unified_commands import handle_unified_command

        with tempfile.TemporaryDirectory() as td:
            db = Path(td) / "u.sqlite3"
            guest = handle_unified_command("وضع المالك", db_path=db, channel="telegram", user_id="999", is_owner=False)
            self.assertIn("المالك فقط", guest["reply"])
            owner_tg = handle_unified_command("وضع المالك", db_path=db, channel="telegram", user_id="111", is_owner=True)
            self.assertIn("مفعّل", owner_tg["reply"])
            off = handle_unified_command("وضع مستخدم", db_path=db, channel="telegram", user_id="111", is_owner=True)
            self.assertIn("وضع المستخدم", off["reply"])
            web = handle_unified_command("شغل وضع المالك", db_path=db, channel="web", user_id="guest", is_owner=False)
            self.assertEqual(web["action"], "open_owner_phrase")
            rst = handle_unified_command("اعاده تعيين وضع المالك", db_path=db, channel="web", user_id="guest", is_owner=False)
            self.assertEqual(rst["action"], "open_owner_reset")
            self.assertIn("الإيميل", rst["reply"])
            rst_guest = handle_unified_command("اعاده تعيين fahdooooz go", db_path=db, channel="telegram", user_id="999", is_owner=False)
            self.assertIn("المالك فقط", rst_guest["reply"])
            # Record 17: guest/lent-phone mode phrases (Telegram remote control).
            from zimil.web.unified_commands import detect_guest_mode_phrase

            self.assertEqual(detect_guest_mode_phrase("وضع الضيف"), "on")
            self.assertEqual(detect_guest_mode_phrase("يا زميل فعل وضع الضيف"), "on")
            self.assertEqual(detect_guest_mode_phrase("الغاء وضع الضيف"), "off")
            self.assertIsNone(detect_guest_mode_phrase("ايه اخبار الطقس النهارده"))
            _gstore = AuthStore(db)
            _gstore.setup_owner("owner", "pw-12345")
            gon = handle_unified_command("وضع الضيف", db_path=db, channel="telegram", user_id="111", is_owner=True)
            self.assertEqual(gon["action"], "guest_on")
            self.assertTrue(_gstore.get_guest_mode()["enabled"])
            goff = handle_unified_command("الغاء وضع الضيف", db_path=db, channel="telegram", user_id="111", is_owner=True)
            self.assertEqual(goff["action"], "guest_off")
            self.assertFalse(_gstore.get_guest_mode()["enabled"])
            gguest = handle_unified_command("وضع الضيف", db_path=db, channel="telegram", user_id="999", is_owner=False)
            self.assertIn("المالك فقط", gguest["reply"])

    def test_ownerreset_waits_for_camera_when_face_enrolled(self) -> None:
        from zimil.web.unified_commands import handle_unified_command

        with tempfile.TemporaryDirectory() as td:
            db = Path(td) / "r.sqlite3"
            store = AuthStore(db)
            owner = store.setup_owner("owner", "pw-12345")
            FaceProfileStore(db).enroll_face(str(owner["id"]), [_frame(24), _frame(26)])
            res = handle_unified_command("/ownerreset confirm", db_path=db, channel="telegram", user_id="111", is_owner=True)
            self.assertIn("الكاميرا", res["reply"])
            self.assertIn("كود", res["reply"])
            self.assertTrue(AuthStore(db).has_owner())  # NOT wiped yet


class TestProviderKeysSafeDetection(unittest.TestCase):
    def test_groq_gemini_configured_without_leaking_values(self) -> None:
        env = {"GROQ_API_KEY": "gsk-test-secret-value", "GEMINI_API_KEY": "aiza-test-secret-value"}
        with mock.patch.dict(os.environ, env, clear=False):
            prov = config.detect_configured_providers()
            self.assertTrue(prov["groq"]["configured"])
            self.assertTrue(prov["gemini"]["configured"])
            self.assertNotIn("gsk-test-secret-value", str(prov))
            self.assertNotIn("aiza-test-secret-value", str(prov))

    def test_load_env_fills_previously_empty_values(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            env_file = Path(td) / ".env"
            env_file.write_text("GROQ_API_KEY=from-file-123\n", encoding="utf-8")
            with mock.patch.dict(os.environ, {"GROQ_API_KEY": ""}, clear=False):
                config.load_env(env_file)
                self.assertEqual(os.environ.get("GROQ_API_KEY"), "from-file-123")


class TestBiometricGateOverHttp(unittest.TestCase):
    def test_camera_first_phrase_passphrase_and_voice_training(self) -> None:
        from web_app import create_server

        with tempfile.TemporaryDirectory() as td:
            server, _state = create_server(host="127.0.0.1", port=0, data_dir=Path(td), load_env=False)
            port = server.server_address[1]
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()

            def req(path, payload=None, cookie="", ua="PhoneUA-A"):
                data = json.dumps(payload).encode() if payload is not None else None
                r = urllib.request.Request(
                    f"http://127.0.0.1:{port}{path}", data=data,
                    headers={"Content-Type": "application/json", "User-Agent": ua},
                    method="POST" if payload is not None else "GET",
                )
                if cookie:
                    r.add_header("Cookie", cookie)
                try:
                    with urllib.request.urlopen(r, timeout=20) as resp:
                        return resp.status, json.loads(resp.read().decode() or "{}"), resp.headers.get_all("Set-Cookie")
                except urllib.error.HTTPError as e:
                    return e.code, json.loads(e.read().decode() or "{}"), []

            frames_good = [_frame(25), _frame(27)]
            frames_bad = [_frame(24, invert=True), _frame(26, invert=True)]
            try:
                st, body, cks = req("/api/auth/setup", {"username": "owner", "password": "pw-12345"}, ua="PhoneUA-A")
                self.assertEqual(st, 200, body)
                cookie_a = cks[0].split(";")[0]

                # Bootstrap: phrase set works before any face exists.
                st, body, _ = req("/api/auth/owner/passphrase", {"password": "pw-12345", "phrase": "salam2026"}, cookie=cookie_a, ua="PhoneUA-A")
                self.assertEqual(st, 200, body)

                # Enroll the face (owner session).
                st, body, _ = req("/api/auth/biometric/face/enroll", {"frames": [_frame(24), _frame(26)]}, cookie=cookie_a, ua="PhoneUA-A")
                self.assertEqual(st, 200, body)
                self.assertTrue(body.get("face_enrolled"))

                # New device: the correct phrase ALONE is no longer enough.
                st, body, _ = req("/api/auth/owner/phrase", {"phrase": "salam2026"}, ua="PcUA-B")
                self.assertEqual(st, 403, body)
                self.assertTrue(body.get("camera_required"))

                # Challenge + wrong face -> rejected; right face -> phrase opens owner mode.
                st, body, _ = req("/api/auth/biometric/challenge", {"action": "owner_on"}, ua="PcUA-B")
                self.assertEqual(st, 200, body)
                tok = body["token"]
                self.assertTrue(body.get("face_enrolled"))
                st, body, _ = req("/api/auth/biometric/face/verify", {"token": tok, "frames": frames_bad}, ua="PcUA-B")
                self.assertFalse(body.get("face_ok"))
                st, body, _ = req("/api/auth/owner/phrase", {"phrase": "salam2026", "biometric_token": tok}, ua="PcUA-B")
                self.assertEqual(st, 403, body)
                st, body, _ = req("/api/auth/biometric/face/verify", {"token": tok, "frames": frames_good}, ua="PcUA-B")
                self.assertTrue(body.get("face_ok"), body)
                st, body, cks2 = req("/api/auth/owner/phrase", {"phrase": "salam2026", "biometric_token": tok}, ua="PcUA-B")
                self.assertEqual(st, 200, body)
                self.assertTrue(body.get("is_owner"))
                cookie_b = cks2[0].split(";")[0]  # PcUA-B is now the bound owner device
                # Single-use: the same token cannot open a second session.
                st, body, _ = req("/api/auth/owner/phrase", {"phrase": "salam2026", "biometric_token": tok}, ua="PcUA-C")
                self.assertEqual(st, 403, body)

                # Voice training is camera-first too: voice before face -> 403.
                st, body, _ = req("/api/auth/biometric/challenge", {"action": "voice_train"}, ua="PcUA-B")
                vtok = body["token"]
                wav_b64 = base64.b64encode(_sine_wav(130.0)).decode("ascii")
                st, body, _ = req("/api/auth/biometric/voice/verify", {"token": vtok, "wav_b64": wav_b64, "mood": "normal"}, ua="PcUA-B")
                self.assertEqual(st, 403, body)
                st, body, _ = req("/api/auth/biometric/face/verify", {"token": vtok, "frames": frames_good}, ua="PcUA-B")
                self.assertTrue(body.get("face_ok"), body)
                for mood, freq in zip(VALID_MOODS, (130.0, 124.0, 142.0, 118.0, 152.0)):
                    st, body, _ = req(
                        "/api/auth/biometric/voice/verify",
                        {"token": vtok, "wav_b64": base64.b64encode(_sine_wav(freq, secs=2.0)).decode("ascii"), "mood": mood},
                        ua="PcUA-B",
                    )
                    self.assertEqual(st, 200, body)
                    self.assertEqual(body.get("mode"), "enroll")
                self.assertTrue(body["voice_training"]["ready"], body)
                self.assertEqual(body["voice_training"]["message"], "تمام صوتك معروف ومميز جدا ✅")

                # Changing the recognition phrase now also needs the camera.
                st, body, _ = req("/api/auth/owner/passphrase", {"password": "pw-12345", "phrase": "newphrase7"}, cookie=cookie_b, ua="PcUA-B")
                self.assertEqual(st, 403, body)
                self.assertTrue(body.get("camera_required"))
                st, body, _ = req("/api/auth/biometric/challenge", {"action": "passphrase_set"}, cookie=cookie_b, ua="PcUA-B")
                ptok = body["token"]
                st, body, _ = req("/api/auth/biometric/face/verify", {"token": ptok, "frames": frames_good}, ua="PcUA-B")
                self.assertTrue(body.get("face_ok"), body)
                st, body, _ = req("/api/auth/owner/passphrase", {"password": "pw-12345", "phrase": "newphrase7", "biometric_token": ptok}, cookie=cookie_b, ua="PcUA-B")
                self.assertEqual(st, 200, body)
            finally:
                server.shutdown()
                server.server_close()
                thread.join(timeout=5)

    def _boot(self, td: str):
        from web_app import create_server

        server, _state = create_server(host="127.0.0.1", port=0, data_dir=Path(td), load_env=False)
        port = server.server_address[1]
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()

        def req(path, payload=None, cookie="", ua="PhoneUA-A"):
            data = json.dumps(payload).encode() if payload is not None else None
            r = urllib.request.Request(
                f"http://127.0.0.1:{port}{path}", data=data,
                headers={"Content-Type": "application/json", "User-Agent": ua},
                method="POST" if payload is not None else "GET",
            )
            if cookie:
                r.add_header("Cookie", cookie)
            try:
                with urllib.request.urlopen(r, timeout=20) as resp:
                    return resp.status, json.loads(resp.read().decode() or "{}"), resp.headers.get_all("Set-Cookie")
            except urllib.error.HTTPError as e:
                return e.code, json.loads(e.read().decode() or "{}"), []

        return server, thread, req

    def test_face_challenge_locks_after_three_wrong_attempts(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            server, thread, req = self._boot(td)
            try:
                st, body, cks = req("/api/auth/setup", {"username": "owner", "password": "pw-12345"}, ua="PhoneUA-A")
                self.assertEqual(st, 200, body)
                cookie = cks[0].split(";")[0]
                st, body, _ = req("/api/auth/biometric/face/enroll", {"frames": [_frame(24), _frame(26)]}, cookie=cookie, ua="PhoneUA-A")
                self.assertEqual(st, 200, body)
                st, body, _ = req("/api/auth/biometric/challenge", {"action": "owner_on"}, ua="PcUA-B")
                tok = body["token"]
                bad = [_frame(24, invert=True), _frame(26, invert=True)]
                for i in (1, 2):
                    st, body, _ = req("/api/auth/biometric/face/verify", {"token": tok, "frames": bad}, ua="PcUA-B")
                    self.assertFalse(body.get("face_ok"))
                    self.assertFalse(body.get("locked"))
                st, body, _ = req("/api/auth/biometric/face/verify", {"token": tok, "frames": bad}, ua="PcUA-B")
                self.assertTrue(body.get("locked"), body)
                # Challenge is dead: even the right face cannot revive it.
                st, body, _ = req("/api/auth/biometric/face/verify", {"token": tok, "frames": [_frame(25), _frame(27)]}, ua="PcUA-B")
                self.assertEqual(st, 403, body)
            finally:
                server.shutdown(); server.server_close(); thread.join(timeout=5)

    def test_voice_retries_stay_open_after_face_passes(self) -> None:
        # Record 16: face passed live but voice keeps failing (noise/other
        # voices) — the gate stays with him: cap is 6 voice tries, not 3.
        with tempfile.TemporaryDirectory() as td:
            server, thread, req = self._boot(td)
            db = Path(td) / "mind_memory.sqlite3"
            try:
                st, body, cks = req("/api/auth/setup", {"username": "owner", "password": "pw-12345"}, ua="PhoneUA-A")
                self.assertEqual(st, 200, body)
                cookie = cks[0].split(";")[0]
                st, body, _ = req("/api/auth/biometric/face/enroll", {"frames": [_frame(24), _frame(26)]}, cookie=cookie, ua="PhoneUA-A")
                self.assertEqual(st, 200, body)
                oid = str(AuthStore(db).get_owner()["id"])
                vstore = VoiceProfileStore(db)
                for mood in VALID_MOODS:
                    vstore.enroll(_feats(), mood=mood, owner_id=oid)
                self.assertTrue(vstore.training_status(oid)["ready"])
                vstore.set_lock(True, owner_id=oid)
                st, body, _ = req("/api/auth/biometric/challenge", {"action": "owner_on"}, ua="PcUA-B")
                tok = body["token"]
                st, body, _ = req("/api/auth/biometric/face/verify", {"token": tok, "frames": [_frame(25), _frame(27)]}, ua="PcUA-B")
                self.assertTrue(body.get("face_ok"), body)
                wrong = {"f0_hz": 320.0, "zcr": 0.3, "rms": 0.2, "centroid_hz": 3000.0,
                         "bands": [40.0] * 12, "syllables_per_sec": 3.4, "duration_s": 2.5}
                for i in (1, 2, 3):
                    st, body, _ = req("/api/auth/biometric/voice/verify", {"token": tok, "features": wrong}, ua="PcUA-B")
                    self.assertEqual(st, 200, body)
                    self.assertFalse(body.get("voice_ok"), body)
                    self.assertFalse(body.get("locked"), f"locked too early at try {i}: {body}")
                self.assertEqual(body.get("attempts_left"), 3)  # cap 6 after face pass
                for i in (4, 5):
                    st, body, _ = req("/api/auth/biometric/voice/verify", {"token": tok, "features": wrong}, ua="PcUA-B")
                    self.assertFalse(body.get("locked"), body)
                st, body, _ = req("/api/auth/biometric/voice/verify", {"token": tok, "features": wrong}, ua="PcUA-B")
                self.assertTrue(body.get("locked"), body)  # 6th failure locks
            finally:
                server.shutdown(); server.server_close(); thread.join(timeout=5)

    def test_guest_mode_gate_targets_lent_device(self) -> None:
        # Record 17: guest mode enabled for THIS device fingerprint locks the
        # lent phone (user AND owner sessions) to the allowed scopes; other
        # devices are unaffected; the toggle endpoint lifts it.
        import hashlib

        with tempfile.TemporaryDirectory() as td:
            server, thread, req = self._boot(td)
            db = Path(td) / "mind_memory.sqlite3"
            try:
                st, body, cks = req("/api/auth/setup", {"username": "owner", "password": "pw-12345"}, ua="PhoneUA-A")
                self.assertEqual(st, 200, body)
                cookie_owner = cks[0].split(";")[0]
                AuthStore(db).create_user("member1", "member-pass-1", email="m1@example.com")
                # Email login works over HTTP too (new-phone restore identity).
                st, body, cks = req("/api/auth/login", {"username": "m1@example.com", "password": "member-pass-1"}, ua="PhoneUA-A")
                self.assertEqual(st, 200, body)
                cookie_user = cks[0].split(";")[0]
                fp_a = hashlib.sha256("PhoneUA-A".encode()).hexdigest()[:32]
                AuthStore(db).set_guest_mode(True, ["chat"], fp_a)
                # Lent device: settings write + memory read are refused…
                st, body, _ = req("/api/settings", {"thinking_level": "low"}, cookie=cookie_user, ua="PhoneUA-A")
                self.assertEqual(st, 403, body)
                self.assertTrue(body.get("guest_mode"))
                st, body, _ = req("/api/memory", None, cookie=cookie_user, ua="PhoneUA-A")
                self.assertEqual(st, 403, body)
                # …even for the owner session still open on that phone.
                st, body, _ = req("/api/settings", {"thinking_level": "low"}, cookie=cookie_owner, ua="PhoneUA-A")
                self.assertEqual(st, 403, body)
                self.assertTrue(body.get("guest_mode"))
                # Allowed scope (chat) still works on the lent device.
                st, body, _ = req("/api/chats", None, cookie=cookie_user, ua="PhoneUA-A")
                self.assertEqual(st, 200, body)
                # A different device is not the guest target.
                st, body, _ = req("/api/settings", {"thinking_level": "low"}, cookie=cookie_user, ua="PcUA-B")
                self.assertNotEqual(st, 403, body)
                self.assertFalse(body.get("guest_mode"))
                # Status reports the lock for this device.
                st, body, _ = req("/api/auth/status", None, cookie=cookie_user, ua="PhoneUA-A")
                self.assertTrue(body["guest_mode"]["active"], body)
                self.assertEqual(body["guest_mode"]["allowed"], ["chat"])
                # Owner lifts it (no face enrolled yet -> bootstrap biometric pass).
                st, body, _ = req("/api/auth/guest", {"enabled": False, "allowed": ["chat"]}, cookie=cookie_owner, ua="PhoneUA-A")
                self.assertEqual(st, 200, body)
                st, body, _ = req("/api/settings", {"thinking_level": "low"}, cookie=cookie_user, ua="PhoneUA-A")
                self.assertNotEqual(st, 403, body)
            finally:
                server.shutdown(); server.server_close(); thread.join(timeout=5)

    def test_guest_dictation_parser_and_handler(self) -> None:
        # Record 18: the owner DICTATES the lent phone's allowed places —
        # «تلفوني هيكون مع صاحبي خليه يقدر يستخدم المحادثة والذاكرة بس».
        from zimil.web.unified_commands import detect_guest_dictation, handle_unified_command, parse_guest_scopes

        self.assertEqual(parse_guest_scopes("خليه يقدر يستخدم المحادثة الصوتية والذاكرة بس"), ["voice", "memory"])
        self.assertEqual(
            detect_guest_dictation("يا زميل تلفوني هيكون مع صاحبي خليه يقدر يستخدم المحادثة والدروس بس وأي حاجة تانية ممنوعة"),
            {"mode": "on", "scopes": ["chat", "memory"]},
        )
        self.assertIsNone(detect_guest_dictation("بكلم صحبي عن المحادثة والدروس بكرة"))
        self.assertIsNone(parse_guest_scopes("ايه اخبار النهارده"))
        with tempfile.TemporaryDirectory() as td:
            db = Path(td) / "mind.sqlite3"
            store = AuthStore(db)
            store.setup_owner("owner", "pw-12345")
            res = handle_unified_command(
                "تلفوني هيكون مع صاحبي خليه يقدر يستخدم المحادثة والذاكرة بس",
                db_path=db, channel="telegram", user_id="111", is_owner=True,
            )
            self.assertEqual(res["action"], "guest_on")
            self.assertEqual(res["allowed"], ["chat", "memory"])
            self.assertTrue(store.get_guest_mode()["enabled"])
            self.assertEqual(store.get_guest_mode()["allowed"], ["chat", "memory"])
            # a proven-stranger voice (defense in depth at the handler) refused
            store.set_guest_mode(False)
            res2 = handle_unified_command(
                "تلفوني هيكون مع صاحبي خليه يقدر يستخدم المحادثة بس",
                db_path=db, channel="telegram", user_id="222", is_owner=True, voice_verified=False,
            )
            self.assertIn("مش صوت المالك", res2["reply"])
            self.assertFalse(store.get_guest_mode()["enabled"])

    def test_guest_dictation_by_owner_voice_note_over_telegram(self) -> None:
        # Record 18 flagship (the owner): dictate by VOICE NOTE from anywhere —
        # ZiMiL transcribes it, proves the speaker is the owner by voiceprint,
        # and scopes the lent phone immediately. A stranger's voice note is
        # refused out loud and changes nothing. Sent from a NON-owner chat to
        # prove the decision rests on the voiceprint, not the chat id.
        import zimil.web.telegram_bot as _tg
        from zimil.voice.voice_guard import VoiceProfileStore, extract_wav_features

        owner_wav = _wav_tone(220.0, 2.0)
        stranger_wav = _wav_tone(880.0, 2.0)
        dictation = "يا زميل تلفوني هيكون مع صاحبي خليه يقدر يستخدم المحادثة والذاكرة بس وكل حاجة تانية ممنوعة"
        sent: list[str] = []
        saved_env = {k: os.environ.get(k) for k in ("TELEGRAM_BOT_TOKEN", "TELEGRAM_OWNER_CHAT_ID", "TELEGRAM_WEBHOOK_SECRET")}
        os.environ["TELEGRAM_BOT_TOKEN"] = "dummy-token"
        os.environ["TELEGRAM_OWNER_CHAT_ID"] = "999"
        os.environ.pop("TELEGRAM_WEBHOOK_SECRET", None)
        orig_dl, orig_stt = _tg._download_voice_bytes, _tg.transcribe_voice_note
        orig_conv, orig_send = _tg.convert_audio_to_wav16, _tg.send_telegram_reply
        current = {"wav": owner_wav}
        _gate53b = None
        _tg._download_voice_bytes = lambda token, fid, timeout=12: (current["wav"], ".ogg")
        _tg.transcribe_voice_note = lambda audio_bytes, ext=".ogg": (dictation, "mock-stt")
        _tg.convert_audio_to_wav16 = lambda audio_bytes, ext=".ogg": audio_bytes
        _tg.send_telegram_reply = lambda token, chat_id, text, reply_markup=None: sent.append(str(text)) or True
        try:
            with tempfile.TemporaryDirectory() as td:
                server, thread, req = self._boot(td)
                db = Path(td) / "mind_memory.sqlite3"
                try:
                    st, body, _ = req("/api/auth/setup", {"username": "owner", "password": "pw-12345"}, ua="PhoneUA-A")
                    self.assertEqual(st, 200, body)
                    store = AuthStore(db)
                    owner_id = str(store.get_owner()["id"])
                    vstore = VoiceProfileStore(db)
                    vstore.enroll(extract_wav_features(owner_wav), mood="normal", label="test", owner_id=owner_id)
                    vstore.set_lock(True, 0.9, owner_id=owner_id)
                    # Record 53 gate: completed voiceprint assumed here so
                    # the verified-owner-voice guest flow is exercised.
                    from unittest.mock import patch as _patch53b

                    _gate53b = _patch53b(
                        "zimil.voice.selfedit_gate.voiceprint_fully_ready",
                        return_value=(True, {}))
                    _gate53b.start()
                    payload = {"message": {"chat": {"id": 555}, "voice": {"file_id": "fake-file"}}}
                    st, body, _ = req("/api/telegram/webhook", payload)
                    self.assertEqual(st, 200, body)
                    self.assertEqual(body.get("guest_voice"), "owner", body)
                    self.assertTrue(any("تم التحقق بالصوت" in s for s in sent), sent)
                    gm = store.get_guest_mode()
                    self.assertTrue(gm["enabled"], gm)
                    self.assertEqual(gm["allowed"], ["chat", "memory"])
                    # stranger speaker: refused, nothing changes
                    store.set_guest_mode(False)
                    sent.clear()
                    current["wav"] = stranger_wav
                    st, body, _ = req("/api/telegram/webhook", payload)
                    self.assertEqual(body.get("guest_voice"), "refused", body)
                    self.assertTrue(any("مش صوت المالك" in s for s in sent), sent)
                    self.assertFalse(store.get_guest_mode()["enabled"])
                finally:
                    if _gate53b is not None:
                        _gate53b.stop()
                    server.shutdown(); server.server_close(); thread.join(timeout=5)
        finally:
            if _gate53b is not None:
                _gate53b.stop()
            _tg._download_voice_bytes, _tg.transcribe_voice_note = orig_dl, orig_stt
            _tg.convert_audio_to_wav16, _tg.send_telegram_reply = orig_conv, orig_send
            for k, v in saved_env.items():
                if v is None:
                    os.environ.pop(k, None)
                else:
                    os.environ[k] = v

    def test_recovery_email_reset_channel(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            server, thread, req = self._boot(td)
            db = Path(td) / "mind_memory.sqlite3"
            try:
                st, body, cks = req("/api/auth/setup", {"username": "owner", "password": "pw-12345"}, ua="PhoneUA-A")
                self.assertEqual(st, 200, body)
                cookie = cks[0].split(";")[0]
                st, body, _ = req("/api/auth/biometric/face/enroll", {"frames": [_frame(24), _frame(26)]}, cookie=cookie, ua="PhoneUA-A")
                self.assertEqual(st, 200, body)
                # Recovery email: wrong password rejected, right one stored (server-side).
                st, body, _ = req("/api/auth/owner/email", {"email": "owner@example.com", "password": "wrong-pw"}, cookie=cookie, ua="PhoneUA-A")
                self.assertEqual(st, 403, body)
                st, body, _ = req("/api/auth/owner/email", {"email": "owner@example.com", "password": "pw-12345"}, cookie=cookie, ua="PhoneUA-A")
                self.assertEqual(st, 200, body)
                self.assertEqual(AuthStore(db).recovery_email(), "owner@example.com")
                # Reset challenge + email code (SMTP sending itself is env-gated;
                # the code is minted here exactly as the endpoint would mint it).
                st, body, _ = req("/api/auth/biometric/challenge", {"action": "owner_reset"}, ua="PcUA-B")
                self.assertEqual(st, 200, body)
                tok = body["token"]
                st, body, _ = req("/api/auth/owner/reset", {"token": tok}, ua="PcUA-B")
                self.assertEqual(st, 403, body)  # nothing confirmed yet
                owner_id = str(AuthStore(db).get_owner()["id"])
                code = FaceProfileStore(db).create_email_code(owner_id, "owner@example.com")
                st, body, _ = req("/api/auth/biometric/email/verify", {"token": tok, "code": "999999" if code != "999999" else "111111"}, ua="PcUA-B")
                self.assertFalse(body.get("email_ok"))
                st, body, _ = req("/api/auth/biometric/email/verify", {"token": tok, "code": code}, ua="PcUA-B")
                self.assertTrue(body.get("email_ok"), body)
                # Record-15 chain: email alone is NOT enough — the camera must
                # confirm on the same challenge first (face is always mandatory).
                st, body, _ = req("/api/auth/owner/reset", {"token": tok}, ua="PcUA-B")
                self.assertEqual(st, 403, body)
                st, body, _ = req("/api/auth/biometric/face/verify", {"token": tok, "frames": [_frame(25), _frame(27)]}, ua="PcUA-B")
                self.assertTrue(body.get("face_ok"), body)
                st, body, _ = req("/api/auth/owner/reset", {"token": tok}, ua="PcUA-B")
                self.assertEqual(st, 200, body)
                self.assertFalse(AuthStore(db).has_owner())
                self.assertFalse(FaceProfileStore(db).has_face(owner_id))  # biometrics wiped too
            finally:
                server.shutdown(); server.server_close(); thread.join(timeout=5)


if __name__ == "__main__":
    unittest.main()
