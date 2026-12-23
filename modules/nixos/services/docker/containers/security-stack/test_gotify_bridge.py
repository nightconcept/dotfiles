"""Check delivery, restart, rotation, partial writes and failed requests."""

import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import gotify_bridge


class BridgeTest(unittest.TestCase):
    """Exercise the persisted cursor with actual EVE files."""

    def test_resume_retry_rotation_and_partial_lines(self):
        """Never checkpoint an undelivered alert or an incomplete record."""
        with tempfile.TemporaryDirectory() as directory:
            log = Path(directory) / "eve.json"
            state = Path(directory) / "position.json"
            alert = json.dumps({"event_type": "alert", "alert": {"signature": "test"}})
            log.write_text('{"event_type":"flow"}\ninvalid\n' + alert + "\n")
            send = mock.Mock(side_effect=OSError("offline"))
            with self.assertRaises(OSError):
                gotify_bridge.forward(log, state, send)
            send.side_effect = None
            gotify_bridge.forward(log, state, send)
            gotify_bridge.forward(log, state, send)
            self.assertEqual(send.call_count, 2)
            with log.open("a") as output:
                output.write(alert)
            gotify_bridge.forward(log, state, send)
            self.assertEqual(send.call_count, 2)
            with log.open("a") as output:
                output.write("\n")
            log.rename(log.with_suffix(".json.1"))
            log.write_text(alert + "\n")
            gotify_bridge.forward(log, state, send)
            gotify_bridge.forward(log, state, send)
            self.assertEqual(send.call_count, 4)
            log.write_text("{}\n")
            gotify_bridge.forward(log, state, send)
            self.assertEqual(json.loads(state.read_text())["offset"], 3)

    def test_gotify_request(self):
        """Use Gotify authentication headers and exclude packet payloads."""
        with mock.patch("gotify_bridge.request.urlopen") as urlopen:
            gotify_bridge.notify(
                {"alert": {"signature": "test"}, "payload": "private"},
                "http://gotify/",
                "secret",
            )
            req = urlopen.call_args.args[0]
            self.assertEqual(req.full_url, "http://gotify/message")
            self.assertEqual(req.get_header("X-gotify-key"), "secret")
            self.assertNotIn("private", req.data.decode())
            self.assertNotIn("secret", req.full_url)


class ThrottleTest(unittest.TestCase):
    """Only urgent, non-repeating alerts reach the phone."""

    @staticmethod
    def alert(severity=1, sid=100, src="10.0.0.1", dest="10.0.0.2"):
        """Build a minimal EVE alert."""
        return {
            "event_type": "alert",
            "src_ip": src,
            "dest_ip": dest,
            "alert": {"severity": severity, "signature_id": sid, "signature": "x"},
        }

    def test_low_severity_is_dropped(self):
        """Severity 3 INFO alerts stay in EveBox and do not buzz the phone."""
        throttle = gotify_bridge.Throttle()
        self.assertTrue(throttle.allow(self.alert(1)))
        self.assertTrue(throttle.allow(self.alert(2, sid=101)))
        self.assertFalse(throttle.allow(self.alert(3, sid=102)))

    def test_missing_severity_passes(self):
        """An alert without a severity is never silenced."""
        self.assertTrue(gotify_bridge.Throttle().allow({"alert": {"signature": "test"}}))

    def test_repeat_waits_for_cooldown(self):
        """The same signature between the same hosts repeats only after the cooldown."""
        now = [0.0]
        throttle = gotify_bridge.Throttle(cooldown=3600, clock=lambda: now[0])
        self.assertTrue(throttle.allow(self.alert()))
        now[0] = 3599
        self.assertFalse(throttle.allow(self.alert()))
        now[0] = 3601
        self.assertTrue(throttle.allow(self.alert()))

    def test_different_host_or_signature_is_separate(self):
        """A new source, destination or signature is a new alert."""
        throttle = gotify_bridge.Throttle()
        self.assertTrue(throttle.allow(self.alert()))
        self.assertTrue(throttle.allow(self.alert(src="10.0.0.9")))
        self.assertTrue(throttle.allow(self.alert(dest="10.0.0.9")))
        self.assertTrue(throttle.allow(self.alert(sid=999)))

    def test_state_stays_bounded(self):
        """Old entries are pruned once the table grows large."""
        now = [0.0]
        throttle = gotify_bridge.Throttle(cooldown=10, clock=lambda: now[0])
        for i in range(5001):
            throttle.allow(self.alert(sid=i))
        now[0] = 100
        throttle.allow(self.alert(sid=-1))
        self.assertLess(len(throttle.last_sent), 5)


if __name__ == "__main__":
    unittest.main()
