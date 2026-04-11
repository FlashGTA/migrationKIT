import io
import json
import sys
import urllib.error
from pathlib import Path

import pytest

import migration_kit.draft_spec as draft_spec_module

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"

if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))


class OpenAIResponsesHarness:
    def __init__(self, monkeypatch: pytest.MonkeyPatch) -> None:
        self._monkeypatch = monkeypatch

    def prepare_members_inputs(self, target_dir: Path, source_text: str) -> None:
        source_path = target_dir / "fixtures" / "members.csv"
        source_path.write_text(source_text, encoding="utf-8")

        code_table_path = target_dir / "refs" / "status-codes.csv"
        code_table_path.parent.mkdir(parents=True, exist_ok=True)
        code_table_path.write_text(
            "field,source,target\nstatus_code,ACTIVE_OLD,ACTIVE\nstatus_code,INACTIVE_OLD,INACTIVE\n",
            encoding="utf-8",
        )

    def set_env(self, **values: str | None) -> None:
        for key, value in values.items():
            if value is None:
                self._monkeypatch.delenv(key, raising=False)
            else:
                self._monkeypatch.setenv(key, value)

    def stub_request_field_hints(
        self,
        *,
        model_name: str = "gpt-5.2",
        field_hints: dict[str, dict[str, object]] | None = None,
    ) -> None:
        self._stub_request_field_hints(
            "request_openai_field_hints",
            model_name=model_name,
            field_hints=field_hints,
        )

    def stub_chat_request_field_hints(
        self,
        *,
        model_name: str = "gpt-5.2",
        field_hints: dict[str, dict[str, object]] | None = None,
    ) -> None:
        self._stub_request_field_hints(
            "request_openai_chat_completions_field_hints",
            model_name=model_name,
            field_hints=field_hints,
        )

    def _stub_request_field_hints(
        self,
        attribute_name: str,
        *,
        model_name: str,
        field_hints: dict[str, dict[str, object]] | None,
    ) -> None:
        expected_model_name = model_name
        expected_hints = field_hints or self.default_field_hints()

        def fake_request(context: object, model_name: str) -> dict[str, dict[str, object]]:
            assert model_name == expected_model_name
            return expected_hints

        self._monkeypatch.setattr(draft_spec_module, attribute_name, fake_request)

    def stub_send(self, handler: object) -> None:
        self._monkeypatch.setattr(draft_spec_module, "send_openai_responses_request", handler)

    def stub_chat_send(self, handler: object) -> None:
        self._monkeypatch.setattr(draft_spec_module, "send_openai_chat_completions_request", handler)

    @staticmethod
    def default_field_hints() -> dict[str, dict[str, object]]:
        return {
            "member_id": {"source_column": "member_no", "transform": "copy"},
            "full_name": {"source_column": "name", "transform": "copy"},
            "status_code": {"source_column": "status", "transform": "code_map"},
        }

    @classmethod
    def success_payload(cls) -> object:
        return {
            "output_text": json.dumps(
                {
                    "field_hints": [
                        {"field_name": field_name, **hint}
                        for field_name, hint in cls.default_field_hints().items()
                    ]
                }
            )
        }

    @classmethod
    def chat_success_payload(cls) -> object:
        return {
            "choices": [
                {
                    "message": {
                        "content": json.dumps(
                            {
                                "field_hints": [
                                    {"field_name": field_name, **hint}
                                    for field_name, hint in cls.default_field_hints().items()
                                ]
                            }
                        )
                    }
                }
            ]
        }

    @staticmethod
    def http_error(code: int, body: str, reason: str = "error") -> urllib.error.HTTPError:
        return urllib.error.HTTPError(
            url="https://api.openai.test/v1/responses",
            code=code,
            msg=reason,
            hdrs=None,
            fp=io.BytesIO(body.encode("utf-8")),
        )

    @staticmethod
    def network_error(message: str) -> urllib.error.URLError:
        return urllib.error.URLError(message)


@pytest.fixture
def openai_responses_harness(monkeypatch: pytest.MonkeyPatch) -> OpenAIResponsesHarness:
    return OpenAIResponsesHarness(monkeypatch)
