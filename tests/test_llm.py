"""LLM 客户端的瞬时故障重试：429/5xx 指数退避，遵守 Retry-After。"""

from __future__ import annotations

import unittest
from unittest.mock import Mock, patch

from core import llm


def _response(status: int, retry_after: str | None = None) -> Mock:
    response = Mock()
    response.status_code = status
    response.headers = {"Retry-After": retry_after} if retry_after else {}
    response.text = "boom"
    response.json.return_value = {
        "choices": [{"message": {"content": "好的"}}]
    }
    return response


class RetryTests(unittest.TestCase):
    """complete() 的重试只覆盖 429 与 5xx，别的错误码立刻失败。"""

    def complete_with(self, *responses: Mock) -> tuple[str, list]:
        posts: list[Mock] = []

        def fake_post(url, headers=None, json=None, timeout=None):
            posts.append(responses[len(posts)])
            return responses[len(posts) - 1]

        sleeps: list = []
        env = {
            "LLM_API_KEY": "test-key",
            "LLM_API_BASE": "https://api.example.com",
            "LLM_MODEL": "test-model",
        }
        with patch.dict("os.environ", env):
            with patch.object(llm.requests, "post", side_effect=fake_post):
                with patch.object(
                    llm.time, "sleep", side_effect=sleeps.append
                ) as _:
                    text = llm.complete("system", "user")
        return text, sleeps

    def test_a_transient_429_is_retried_and_recovers(self) -> None:
        text, sleeps = self.complete_with(_response(429), _response(200))

        self.assertEqual("好的", text)
        self.assertEqual([llm.BASE_BACKOFF_SECONDS], sleeps)

    def test_a_transient_500_is_retried_and_recovers(self) -> None:
        text, sleeps = self.complete_with(_response(503), _response(200))

        self.assertEqual("好的", text)
        self.assertEqual([llm.BASE_BACKOFF_SECONDS], sleeps)

    def test_a_hard_quota_429_fails_after_three_attempts(self) -> None:
        """硬配额耗尽的 429 重试完仍会失败——那本来就该失败。"""
        with self.assertRaises(RuntimeError):
            self.complete_with(_response(429), _response(429), _response(429))

    def test_the_backoff_is_exponential(self) -> None:
        _, sleeps = self.complete_with(
            _response(429), _response(500), _response(200)
        )

        self.assertEqual(
            [llm.BASE_BACKOFF_SECONDS, llm.BASE_BACKOFF_SECONDS * 2], sleeps
        )

    def test_retry_after_is_honoured(self) -> None:
        _, sleeps = self.complete_with(
            _response(429, retry_after="7"), _response(200)
        )

        self.assertEqual([7.0], sleeps)

    def test_an_absurd_retry_after_is_capped(self) -> None:
        """上游给个天文数字不能把整趟运行睡死。"""
        _, sleeps = self.complete_with(
            _response(429, retry_after="99999"), _response(200)
        )

        self.assertEqual([llm.MAX_SLEEP_SECONDS], sleeps)

    def test_a_client_error_is_not_retried(self) -> None:
        """400/401 这类重试无意义，第一次就该炸出来。"""
        with patch.dict(
            "os.environ",
            {
                "LLM_API_KEY": "test-key",
                "LLM_API_BASE": "https://api.example.com",
                "LLM_MODEL": "test-model",
            },
        ):
            with patch.object(
                llm.requests, "post", return_value=_response(400)
            ) as post:
                with patch.object(llm.time, "sleep") as sleep:
                    with self.assertRaises(RuntimeError):
                        llm.complete("system", "user")

        self.assertEqual(1, post.call_count)
        sleep.assert_not_called()

    def test_anthropic_responses_are_retried_the_same_way(self) -> None:
        """Anthropic 风格的接口走同一条重试路径。"""
        response = _response(429)
        response.json.return_value = {"content": [{"type": "text", "text": "好的"}]}
        ok = _response(200)
        ok.json.return_value = {"content": [{"type": "text", "text": "好的"}]}

        posts: list[Mock] = []

        def fake_post(url, headers=None, json=None, timeout=None):
            posts.append(url)
            return (response, ok)[len(posts) - 1]

        with patch.dict(
            "os.environ",
            {
                "LLM_API_KEY": "test-key",
                "LLM_API_BASE": "https://api.minimaxi.com/anthropic",
                "LLM_MODEL": "test-model",
            },
        ):
            with patch.object(llm.requests, "post", side_effect=fake_post):
                with patch.object(llm.time, "sleep"):
                    text = llm.complete("system", "user")

        self.assertEqual("好的", text)
        self.assertEqual(2, len(posts))


class QuotaExhaustedTests(unittest.TestCase):
    """429 且响应体含「用量上限」之类字样：硬配额耗尽，重试毫无意义。

    2026-11-28 的 Topic 运行就是这样：连续两次撞配额 429，各重试满三次
    才报错，白白睡了十几秒还给不出可读的原因。
    """

    def complete_with_quota(self, body: str):
        response = _response(429)
        response.text = body

        posts: list[Mock] = []

        def fake_post(url, headers=None, json=None, timeout=None):
            posts.append(url)
            return response

        env = {
            "LLM_API_KEY": "test-key",
            "LLM_API_BASE": "https://api.example.com",
            "LLM_MODEL": "test-model",
        }
        with patch.dict("os.environ", env):
            with patch.object(llm.requests, "post", side_effect=fake_post):
                with patch.object(llm.time, "sleep") as sleep:
                    with self.assertRaises(RuntimeError) as ctx:
                        llm.complete("system", "user")
        return ctx.exception, posts, sleep

    def test_a_quota_429_fails_immediately_without_retrying(self) -> None:
        exc, posts, sleep = self.complete_with_quota("Token Plan 已达用量上限")

        self.assertIn("额度已用尽", str(exc))
        self.assertEqual(1, len(posts))
        sleep.assert_not_called()

    def test_the_quota_hint_is_matched_case_insensitively(self) -> None:
        for body in ("Insufficient_quota for this key", "QUOTA EXCEEDED", "余额额度不足"):
            with self.subTest(body=body):
                exc, posts, sleep = self.complete_with_quota(body)

                self.assertIn("额度已用尽", str(exc))
                self.assertEqual(1, len(posts))
                sleep.assert_not_called()

    def test_a_quota_429_on_a_retry_fails_immediately_too(self) -> None:
        """第一次是普通限流、第二次撞上硬配额：也应当场停下。"""
        plain = _response(429)
        quota = _response(429)
        quota.text = "insufficient quota"

        posts: list[Mock] = []

        def fake_post(url, headers=None, json=None, timeout=None):
            posts.append(url)
            return (plain, quota)[len(posts) - 1]

        with patch.dict(
            "os.environ",
            {
                "LLM_API_KEY": "test-key",
                "LLM_API_BASE": "https://api.example.com",
                "LLM_MODEL": "test-model",
            },
        ):
            with patch.object(llm.requests, "post", side_effect=fake_post):
                with patch.object(llm.time, "sleep") as sleep:
                    with self.assertRaises(RuntimeError) as ctx:
                        llm.complete("system", "user")

        self.assertIn("额度已用尽", str(ctx.exception))
        self.assertEqual(2, len(posts))
        self.assertEqual(1, sleep.call_count)


class TimeoutEnvTests(unittest.TestCase):
    """LLM_TIMEOUT（秒，正整数）：生效；非法值回退 120 并提示；不设走默认。"""

    _ENV = {
        "LLM_API_KEY": "test-key",
        "LLM_API_BASE": "https://api.example.com",
        "LLM_MODEL": "test-model",
    }

    def _complete_with_env(self, extra: dict) -> tuple[list, list]:
        timeouts: list = []
        prints: list = []

        def fake_post(url, headers=None, json=None, timeout=None):
            timeouts.append(timeout)
            return _response(200)

        env = dict(self._ENV)
        env.update(extra)
        with patch.dict("os.environ", env):
            with patch.object(llm.requests, "post", side_effect=fake_post):
                with patch.object(llm, "safe_print", side_effect=prints.append):
                    llm.complete("system", "user")
        return timeouts, prints

    def test_llm_timeout_is_honoured(self) -> None:
        timeouts, prints = self._complete_with_env({"LLM_TIMEOUT": "300"})

        self.assertEqual([300], timeouts)
        self.assertEqual([], prints)

    def test_unset_timeout_uses_the_default(self) -> None:
        timeouts, prints = self._complete_with_env({"LLM_TIMEOUT": ""})

        self.assertEqual([llm.DEFAULT_TIMEOUT_SECONDS], timeouts)
        self.assertEqual([], prints)

    def test_invalid_timeout_falls_back_with_a_note(self) -> None:
        """非正整数（含小数、负数、乱串）都回退 120，且说一句人话。"""
        for bad in ("abc", "-5", "0", "12.5"):
            with self.subTest(bad=bad):
                timeouts, prints = self._complete_with_env({"LLM_TIMEOUT": bad})

                self.assertEqual([llm.DEFAULT_TIMEOUT_SECONDS], timeouts)
                self.assertTrue(
                    any("LLM_TIMEOUT" in str(note) for note in prints), prints
                )


class ThinkingEnvTests(unittest.TestCase):
    """LLM_THINKING=off 只对 OpenAI 兼容分支加 thinking 字段；其他值不加。"""

    _ENV = {
        "LLM_API_KEY": "test-key",
        "LLM_API_BASE": "https://api.example.com",
        "LLM_MODEL": "test-model",
    }

    def _request_body(
        self, extra: dict, base: str = "https://api.example.com", anthropic: bool = False
    ) -> dict:
        bodies: list = []
        response = _response(200)
        if anthropic:
            response.json.return_value = {"content": [{"type": "text", "text": "好的"}]}

        def fake_post(url, headers=None, json=None, timeout=None):
            bodies.append(json)
            return response

        env = dict(self._ENV)
        env["LLM_API_BASE"] = base
        env.update(extra)
        with patch.dict("os.environ", env):
            with patch.object(llm.requests, "post", side_effect=fake_post):
                llm.complete("system", "user")
        return bodies[0]

    def test_off_adds_the_zhipu_thinking_flag(self) -> None:
        body = self._request_body({"LLM_THINKING": "off"})

        self.assertEqual({"type": "disabled"}, body["thinking"])

    def test_unset_or_other_values_keep_the_body_unchanged(self) -> None:
        for value in ("", "on", "disabled"):
            with self.subTest(value=value):
                body = self._request_body({"LLM_THINKING": value})

                self.assertNotIn("thinking", body)

    def test_the_anthropic_branch_is_untouched(self) -> None:
        """Anthropic 分支不加任何字段，与 LLM_THINKING 的值无关。"""
        for value in ("off", ""):
            with self.subTest(value=value):
                body = self._request_body(
                    {"LLM_THINKING": value},
                    base="https://api.minimaxi.com/anthropic",
                    anthropic=True,
                )

                self.assertNotIn("thinking", body)


class CompletionTokensTests(unittest.TestCase):
    """complete() 顺手记录最近一次响应的 completion tokens，拿不到是 None。"""

    _ENV = {
        "LLM_API_KEY": "test-key",
        "LLM_API_BASE": "https://api.example.com",
        "LLM_MODEL": "test-model",
    }

    def _complete_with_payload(self, payload: dict, base: str) -> None:
        response = _response(200)
        response.json.return_value = payload
        env = dict(self._ENV)
        env["LLM_API_BASE"] = base
        with patch.dict("os.environ", env):
            with patch.object(llm.requests, "post", return_value=response):
                llm.complete("system", "user")

    def test_openai_usage_is_recorded(self) -> None:
        self._complete_with_payload(
            {
                "choices": [{"message": {"content": "好的"}}],
                "usage": {"completion_tokens": 17000},
            },
            base="https://api.example.com",
        )

        self.assertEqual(17000, llm.last_completion_tokens)

    def test_anthropic_usage_is_recorded(self) -> None:
        self._complete_with_payload(
            {
                "content": [{"type": "text", "text": "好的"}],
                "usage": {"output_tokens": 42},
            },
            base="https://api.minimaxi.com/anthropic",
        )

        self.assertEqual(42, llm.last_completion_tokens)

    def test_missing_usage_is_none(self) -> None:
        self._complete_with_payload(
            {"choices": [{"message": {"content": "好的"}}]},
            base="https://api.example.com",
        )

        self.assertIsNone(llm.last_completion_tokens)


if __name__ == "__main__":
    unittest.main()
