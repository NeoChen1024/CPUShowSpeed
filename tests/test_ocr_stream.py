import asyncio
import base64
import inspect
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock

from cpushowspeed.documents import chandra, ocr_backends
from cpushowspeed.documents.ocr import FINISH_LOOP, LOOP_CHECK_CHARS, PagePayload, _request
from cpushowspeed.documents.ocr_backends import runaway

START = '<div data-bbox="0 0 1000 900" data-label="Table"><table><tbody>'
ROW = "<tr><td></td><td></td><td></td><td></td><td></td></tr>"


def chunk(text: str = "", finish: str | None = None, usage: int | None = None) -> SimpleNamespace:
    return SimpleNamespace(
        choices=[SimpleNamespace(delta=SimpleNamespace(content=text), finish_reason=finish)],
        usage=SimpleNamespace(completion_tokens=usage) if usage is not None else None,
    )


def usage_chunk(tokens: int) -> SimpleNamespace:
    return SimpleNamespace(choices=[], usage=SimpleNamespace(completion_tokens=tokens))


class FakeStream:
    """An SDK stream: records how many chunks were read and whether its generator and connection were closed."""

    def __init__(self, chunks, delay: float = 0.0):
        self.chunks = list(chunks)
        self.delay = delay
        self.read = 0
        self.closed = False
        self._iterator = self._items()

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        self.closed = True

    def __anext__(self):
        return self._iterator.__anext__()

    def __aiter__(self):
        return self._iterator

    async def _items(self):
        for item in self.chunks:
            if self.delay:
                await asyncio.sleep(self.delay)
            self.read += 1
            yield item

    @property
    def generator_closed(self) -> bool:
        return inspect.getasyncgenstate(self._iterator) == inspect.AGEN_CLOSED


def client_for(stream: FakeStream) -> tuple[SimpleNamespace, AsyncMock]:
    create = AsyncMock(return_value=stream)
    return SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=create))), create


def request_in_loop(client, stream: FakeStream, timeout: float) -> tuple[tuple, bool]:
    """Run ``_request`` and report whether the stream's generator was closed before the event loop ended.

    ``asyncio.run`` closes every async generator left open when it shuts the loop down, so the state is read inside the loop.
    """

    async def run():
        result = await _request(client, chandra.MODEL, payload(), timeout)
        return result, stream.generator_closed

    return asyncio.run(run())


def payload() -> PagePayload:
    return PagePayload(None, 1, b"", base64.b64encode(b"png").decode(), 1, 1)


class RunawayTest(unittest.TestCase):
    def test_a_loop_is_recognised_while_it_is_still_being_received(self):
        self.assertTrue(runaway(START + ROW * ocr_backends.MAX_REPEATS))
        self.assertTrue(runaway(START + ROW * ocr_backends.MAX_REPEATS + ROW[:20]))  # wherever the stream was cut
        self.assertTrue(runaway(START + "<tr>" + "<td>0</td>" * ocr_backends.MAX_REPEATS))
        self.assertTrue(runaway(START + "<p>" + "." * ocr_backends.MIN_RUN_CHARS))
        self.assertTrue(runaway("x y " * ocr_backends.MIN_RUN_CHARS))
        paragraph = "<p>" + "The register drives the microinstruction bus to the sequencer. " * 8 + "</p>"
        self.assertTrue(runaway(START + paragraph * ocr_backends.MAX_TEXT_REPEATS))
        self.assertTrue(runaway(START + "<p>Same line of text in the form</p>" * 120))

    def test_what_a_page_can_hold_is_not_a_loop_yet(self):
        self.assertFalse(runaway(START + ROW * (ocr_backends.MAX_REPEATS - 1)))
        self.assertFalse(runaway(START + ROW * ocr_backends.MAX_REPEATS + "<tr><td>Total</td></tr>"))
        self.assertFalse(runaway("<p>Chapter 1" + "." * (ocr_backends.MIN_RUN_CHARS - 1)))
        self.assertFalse(runaway("<tr><td>a</td></tr>" * 100 + "<tr><td>b</td></tr>" * 100))
        self.assertFalse(runaway(""))
        self.assertFalse(runaway(START + ("<p>" + "x" * 493 + "</p>") * (ocr_backends.MAX_TEXT_REPEATS - 1)))
        self.assertFalse(runaway(START + "<p>Same line of text in the form</p>" * 100))
        # A wide blank grid is rows, however many characters they take.
        self.assertFalse(runaway(START + ("<tr>" + "<td></td>" * 31 + "</tr>") * 60))


class StreamedRequestTest(unittest.TestCase):
    def test_a_loop_stops_the_generation_and_closes_the_connection(self):
        loop_chunks = [chunk(START)] + [chunk(ROW) for _ in range(2000)] + [chunk("", "length")]
        stream = FakeStream(loop_chunks)
        client, create = client_for(stream)
        (raw, tokens, finish, error), generator_closed = request_in_loop(client, stream, 30)
        self.assertEqual((finish, error, tokens), (FINISH_LOOP, None, None))
        self.assertTrue(stream.closed)
        self.assertTrue(generator_closed)
        self.assertLess(stream.read, 200 + LOOP_CHECK_CHARS // len(ROW) + 2)
        self.assertTrue(runaway(raw))
        kwargs = create.call_args.kwargs
        self.assertTrue(kwargs["stream"])
        self.assertEqual(kwargs["stream_options"], {"include_usage": True})
        self.assertEqual(kwargs["messages"][0]["content"][1]["text"], chandra.PROMPT)

    def test_a_finished_response_returns_its_text_finish_reason_and_usage(self):
        stream = FakeStream([chunk("<div>"), chunk("Hello</div>", "stop"), usage_chunk(7)])
        client, _ = client_for(stream)
        result = asyncio.run(_request(client, chandra.MODEL, payload(), 30))
        self.assertEqual(result, ("<div>Hello</div>", 7, "stop", None))
        self.assertEqual(stream.read, 3)

    def test_a_stream_that_ends_without_finishing_is_an_error(self):
        client, _ = client_for(FakeStream([chunk("<div>Hel")]))
        raw, _, finish, error = asyncio.run(_request(client, chandra.MODEL, payload(), 30))
        self.assertEqual((raw, finish), ("<div>Hel", None))
        self.assertIn("without a finish reason", error)

    def test_the_timeout_bounds_the_whole_response(self):
        stream = FakeStream([chunk("x") for _ in range(100)] + [chunk("", "stop")], delay=0.01)
        client, _ = client_for(stream)
        (_, _, finish, error), generator_closed = request_in_loop(client, stream, 0.1)
        self.assertIsNone(finish)
        self.assertIn("TimeoutError", error)
        self.assertTrue(stream.closed)
        self.assertTrue(generator_closed)

    def test_a_transport_failure_is_an_error(self):
        create = AsyncMock(side_effect=ConnectionError("refused"))
        client = SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=create)))
        self.assertEqual(asyncio.run(_request(client, chandra.MODEL, payload(), 30)), ("", None, None, "ConnectionError: refused"))


if __name__ == "__main__":
    unittest.main()
