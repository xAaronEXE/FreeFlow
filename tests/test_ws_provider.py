import base64
import json
import socket
import threading
import time
import unittest

import numpy as np

from freeflow.asr.ws import PACKET_WAV_BYTES, WebSocketAsr, build_auth_message
from freeflow.audio import wav_packet

VALID_PACKET_B64 = base64.b64encode(wav_packet(np.zeros(16000, dtype=np.float32))).decode("ascii")
from freeflow.fake_ws import FakeAsrServer
from freeflow.models import AsrError, Context, Transcript


def tone(seconds, freq=440.0, amp=0.25):
    t = np.arange(int(round(seconds * 16000))) / 16000.0
    return (amp * np.sin(2 * np.pi * freq * t)).astype(np.float32)


def feed_full_chunks(provider, audio):
    n = len(audio) // 16000
    for i in range(n):
        chunk = audio[i * 16000:(i + 1) * 16000]
        provider.send_chunk(i, wav_packet(chunk), 0.25, 1.0)
    return n


def raw_connect(server):
    from websockets.sync.client import connect

    return connect(server.url, open_timeout=2, close_timeout=1, proxy=None)


def free_port():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    return port


class WebSocketProviderTests(unittest.TestCase):
    def setUp(self):
        self.servers = []

    def tearDown(self):
        for server in self.servers:
            server.stop()

    def server(self, **kwargs):
        server = FakeAsrServer(**kwargs).start()
        self.servers.append(server)
        return server

    def provider(self, server, token="test-token", commit_ms=900, connect_ms=1000):
        return WebSocketAsr(
            server.url, token=token, language="en",
            connect_timeout_ms=connect_ms, auth_timeout_ms=800, commit_timeout_ms=commit_ms,
        )

    def test_happy_path_pads_tail_and_returns_final(self):
        server = self.server(final_text="Hello from the fake server.")
        provider = self.provider(server)
        partials = []
        audio = tone(2.4)
        ctx = Context(app_name="Slack", app_type="other", dictionary_context=["Kubernetes", "Kubernetes"])
        provider.start(ctx, on_partial=partials.append, audio_source=lambda: audio)
        n = feed_full_chunks(provider, audio)
        self.assertEqual(n, 2)
        transcript = provider.finish(audio, n)
        self.assertIsInstance(transcript, Transcript)
        self.assertEqual(transcript.text, "Hello from the fake server.")
        self.assertEqual(transcript.detected_language, "en")
        self.assertEqual(server.commit_total, 3)
        self.assertEqual(len(server.packets), 3)
        self.assertTrue(all(p == PACKET_WAV_BYTES for p in server.packets))
        self.assertEqual(sum(server.append_counts), 3)
        running = 0
        for pos, count in zip(server.appends, server.append_counts):
            self.assertEqual(pos, running)
            running += count
        self.assertEqual(server.auth_messages[0]["access_token"], "test-token")
        self.assertEqual(server.auth_messages[0]["language"], ["en"])
        self.assertEqual(server.auth_messages[0]["context"]["app"]["name"], "Slack")
        self.assertEqual(server.auth_messages[0]["context"]["dictionary_context"], ["Kubernetes"])
        # exactly one partial arrives before final
        self.assertEqual(partials, [server.partial_text])
        provider.close()

    def test_short_audio_sends_one_padded_packet(self):
        server = self.server(final_text="short")
        provider = self.provider(server)
        audio = tone(0.3)
        provider.start(Context(), on_partial=lambda t: None)
        transcript = provider.finish(audio, 0)
        self.assertEqual(transcript.text, "short")
        self.assertEqual(server.commit_total, 1)
        self.assertEqual(server.packets, [PACKET_WAV_BYTES])
        provider.close()

    def test_exact_one_second_sends_one_packet(self):
        server = self.server(final_text="exact")
        provider = self.provider(server)
        audio = tone(1.0)
        provider.start(Context(), on_partial=lambda t: None)
        n = feed_full_chunks(provider, audio)
        transcript = provider.finish(audio, n)
        self.assertEqual(transcript.text, "exact")
        self.assertEqual(server.commit_total, 1)
        self.assertEqual(len(server.packets), 1)
        provider.close()

    def test_exact_two_seconds_sends_two_packets(self):
        server = self.server(final_text="two")
        provider = self.provider(server)
        audio = tone(2.0)
        provider.start(Context(), on_partial=lambda t: None)
        n = feed_full_chunks(provider, audio)
        transcript = provider.finish(audio, n)
        self.assertEqual(transcript.text, "two")
        self.assertEqual(server.commit_total, 2)
        self.assertEqual(sum(server.append_counts), 2)
        running = 0
        for pos, count in zip(server.appends, server.append_counts):
            self.assertEqual(pos, running)
            running += count
        provider.close()

    def test_large_audio_batches_appends(self):
        server = self.server(mode="echo")
        provider = self.provider(server)
        audio = tone(12.2)
        provider.start(Context(), on_partial=lambda t: None)
        n = feed_full_chunks(provider, audio)
        self.assertEqual(n, 12)
        transcript = provider.finish(audio, n)
        self.assertEqual(transcript.text, "Received 13 packets.")
        self.assertEqual(server.commit_total, 13)
        self.assertEqual(sum(server.append_counts), 13)
        self.assertEqual(server.appends[0], 0)
        running = 0
        for pos, count in zip(server.appends, server.append_counts):
            self.assertEqual(pos, running)
            self.assertLessEqual(count, 10)
            running += count
        provider.close()

    def test_auth_invalid_error(self):
        server = self.server(mode="auth_error")
        provider = self.provider(server, token="wrong")
        provider.start(Context(), on_partial=lambda t: None)
        with self.assertRaises(AsrError) as caught:
            provider.finish(tone(0.5))
        self.assertEqual(caught.exception.code, "AUTH_INVALID")
        self.assertFalse(caught.exception.retryable)
        provider.close()

    def test_auth_close_4001_maps_to_auth_invalid(self):
        server = self.server(mode="auth_close")
        provider = self.provider(server)
        provider.start(Context(), on_partial=lambda t: None)
        with self.assertRaises(AsrError) as caught:
            provider.finish(tone(0.5))
        self.assertEqual(caught.exception.code, "AUTH_INVALID")
        provider.close()

    def test_retryable_server_error(self):
        server = self.server(mode="error_on_commit")
        provider = self.provider(server)
        audio = tone(1.0)
        provider.start(Context(), on_partial=lambda t: None)
        n = feed_full_chunks(provider, audio)
        with self.assertRaises(AsrError) as caught:
            provider.finish(audio, n)
        self.assertEqual(caught.exception.code, "MODEL_TIMEOUT")
        self.assertTrue(caught.exception.retryable)
        provider.close()

    def test_server_close_on_commit_is_connection_closed(self):
        server = self.server(mode="close_on_commit")
        provider = self.provider(server)
        audio = tone(1.0)
        provider.start(Context(), on_partial=lambda t: None)
        n = feed_full_chunks(provider, audio)
        with self.assertRaises(AsrError) as caught:
            provider.finish(audio, n)
        self.assertEqual(caught.exception.code, "CONNECTION_CLOSED")
        self.assertTrue(caught.exception.retryable)
        provider.close()

    def test_final_timeout(self):
        server = self.server(mode="silent")
        provider = self.provider(server, commit_ms=250)
        audio = tone(1.0)
        provider.start(Context(), on_partial=lambda t: None)
        n = feed_full_chunks(provider, audio)
        t0 = time.perf_counter()
        with self.assertRaises(AsrError) as caught:
            provider.finish(audio, n)
        elapsed = time.perf_counter() - t0
        self.assertEqual(caught.exception.code, "FINAL_TIMEOUT")
        self.assertTrue(caught.exception.retryable)
        self.assertLess(elapsed, 2.0)
        provider.close()

    def test_connection_refused(self):
        provider = WebSocketAsr(
            f"ws://127.0.0.1:{free_port()}/v1/dictation", token="t",
            connect_timeout_ms=500, auth_timeout_ms=400, commit_timeout_ms=400,
        )
        provider.start(Context(), on_partial=lambda t: None)
        with self.assertRaises(AsrError) as caught:
            provider.finish(tone(0.5))
        self.assertEqual(caught.exception.code, "CONNECTION_FAILED")
        self.assertTrue(caught.exception.retryable)
        provider.close()

    def test_empty_url_is_config_error(self):
        provider = WebSocketAsr("", token="t")
        with self.assertRaises(AsrError) as caught:
            provider.start(Context(), on_partial=lambda t: None)
        self.assertEqual(caught.exception.code, "CONFIG_ERROR")

    def test_cancel_before_finish_returns_empty(self):
        server = self.server()
        provider = self.provider(server)
        provider.start(Context(), on_partial=lambda t: None)
        feed_full_chunks(provider, tone(1.0))
        provider.cancel()
        self.assertEqual(provider.finish(tone(1.0)).text, "")
        self.assertIsNone(server.commit_total)

    def test_cancel_during_wait_returns_empty(self):
        server = self.server(commit_delay_s=2.0)
        provider = self.provider(server, commit_ms=3000)
        audio = tone(1.0)
        provider.start(Context(), on_partial=lambda t: None)
        n = feed_full_chunks(provider, audio)
        result = {}

        def run_finish():
            result["transcript"] = provider.finish(audio, n)

        thread = threading.Thread(target=run_finish)
        thread.start()
        time.sleep(0.35)
        provider.cancel()
        thread.join(timeout=3.0)
        self.assertFalse(thread.is_alive())
        self.assertEqual(result["transcript"].text, "")

    def test_zero_audio_is_cancelled_without_commit(self):
        server = self.server()
        provider = self.provider(server)
        provider.start(Context(), on_partial=lambda t: None)
        transcript = provider.finish(np.zeros(0, dtype=np.float32))
        self.assertEqual(transcript.text, "")
        time.sleep(0.1)
        self.assertIsNone(server.commit_total)
        provider.close()

    def test_auth_message_shape(self):
        ctx = Context(
            app_name="Outlook", app_type="email", dictionary_context=["Kubernetes", "Kubernetes"] + [str(i) for i in range(1200)],
            before_text="Hi ", after_text="", selected_text="old",
        )
        msg = build_auth_message("tok", "en", ctx)
        self.assertEqual(msg["type"], "auth")
        self.assertEqual(msg["access_token"], "tok")
        self.assertEqual(msg["language"], ["en"])
        self.assertEqual(msg["context"]["app"], {"name": "Outlook", "type": "email"})
        self.assertEqual(len(msg["context"]["dictionary_context"]), 1000)
        self.assertEqual(msg["context"]["dictionary_context"][0], "Kubernetes")
        self.assertEqual(msg["context"]["textbox_contents"]["before_text"], "Hi ")
        self.assertEqual(msg["context"]["textbox_contents"]["selected_text"], "old")
        # No empty sections
        minimal = build_auth_message("tok", "", Context())
        self.assertEqual(minimal, {"type": "auth", "access_token": "tok"})
        bad_type = build_auth_message("tok", "en", Context(app_name="X", app_type="weird"))
        self.assertEqual(bad_type["context"]["app"]["type"], "other")


class FakeServerContractTests(unittest.TestCase):
    """Check the fake server enforces the wire contract used by tests."""

    def setUp(self):
        self.server = FakeAsrServer(mode="no_partials").start()

    def tearDown(self):
        self.server.stop()

    def _auth(self, ws):
        ws.send(json.dumps({"type": "auth", "access_token": "test-token"}))
        self.assertEqual(json.loads(ws.recv(timeout=2))["status"], "auth")

    def _append(self, ws, position=0, packets=None, volumes=None, duration=1.0):
        if packets is None:
            packets = [VALID_PACKET_B64]
        if volumes is None:
            volumes = [0.1] * len(packets)
        ws.send(json.dumps({
            "type": "append", "position": position,
            "audio_packets": {"packets": packets, "volumes": volumes, "packet_duration": duration,
                              "audio_encoding": "wav", "byte_encoding": "base64"},
        }))

    def _expect_error(self, ws, code):
        msg = json.loads(ws.recv(timeout=2))
        self.assertEqual(msg["status"], "error")
        self.assertEqual(msg["code"], code)

    def test_append_before_auth_rejected(self):
        ws = raw_connect(self.server)
        try:
            self._append(ws)
            self._expect_error(ws, "INVALID_MESSAGE")
        finally:
            ws.close()

    def test_position_mismatch(self):
        ws = raw_connect(self.server)
        try:
            self._auth(ws)
            self._append(ws, position=5)
            self._expect_error(ws, "POSITION_MISMATCH")
        finally:
            ws.close()

    def test_chunk_duration_mismatch(self):
        ws = raw_connect(self.server)
        try:
            self._auth(ws)
            self._append(ws, position=0, duration=1.0)
            self._append(ws, position=1, duration=0.5)
            self._expect_error(ws, "CHUNK_DURATION_MISMATCH")
        finally:
            ws.close()

    def test_volume_count_mismatch(self):
        ws = raw_connect(self.server)
        try:
            self._auth(ws)
            self._append(ws, position=0, volumes=[0.1, 0.2])
            self._expect_error(ws, "VOLUME_COUNT_MISMATCH")
        finally:
            ws.close()

    def test_bad_packet_size(self):
        ws = raw_connect(self.server)
        try:
            self._auth(ws)
            self._append(ws, position=0, packets=[base64.b64encode(b"x" * 100).decode()])
            self._expect_error(ws, "INVALID_AUDIO_FORMAT")
        finally:
            ws.close()

    def test_right_size_but_not_a_wav_packet(self):
        ws = raw_connect(self.server)
        try:
            self._auth(ws)
            self._append(ws, position=0, packets=[base64.b64encode(b"x" * PACKET_WAV_BYTES).decode()])
            self._expect_error(ws, "INVALID_AUDIO_FORMAT")
        finally:
            ws.close()

    def test_bad_encoding(self):
        ws = raw_connect(self.server)
        try:
            self._auth(ws)
            valid = base64.b64encode(b"x" * PACKET_WAV_BYTES).decode()
            ws.send(json.dumps({
                "type": "append", "position": 0,
                "audio_packets": {"packets": [valid], "volumes": [0.1], "packet_duration": 1.0,
                                  "audio_encoding": "mp3", "byte_encoding": "base64"},
            }))
            self._expect_error(ws, "INVALID_AUDIO_FORMAT")
        finally:
            ws.close()

    def test_commit_count_mismatch_and_empty_session(self):
        ws = raw_connect(self.server)
        try:
            self._auth(ws)
            ws.send(json.dumps({"type": "commit", "total_packets": 0}))
            self._expect_error(ws, "EMPTY_SESSION")
        finally:
            ws.close()
        server2 = FakeAsrServer(mode="no_partials").start()
        try:
            ws = raw_connect(server2)
            self._auth(ws)
            self._append(ws, position=0)
            ws.send(json.dumps({"type": "commit", "total_packets": 2}))
            self._expect_error(ws, "COMMIT_COUNT_MISMATCH")
            ws.close()
        finally:
            server2.stop()

    def test_valid_session_with_raw_client(self):
        ws = raw_connect(self.server)
        try:
            self._auth(ws)
            self._append(ws, position=0)
            ws.send(json.dumps({"type": "commit", "total_packets": 1}))
            final = json.loads(ws.recv(timeout=2))
            self.assertEqual(final["status"], "text")
            self.assertTrue(final["final"])
            self.assertEqual(final["body"]["text"], self.server.final_text)
            self.assertEqual(self.server.commit_total, 1)
        finally:
            ws.close()


if __name__ == "__main__":
    unittest.main()
