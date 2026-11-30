from app.ai import usage


def test_token_fields_openai_nested_cache():
    fields = usage.token_fields(
        {
            "prompt_tokens": 100,
            "completion_tokens": 50,
            "total_tokens": 150,
            "prompt_tokens_details": {"cached_tokens": 40},
        }
    )
    assert fields["prompt_tokens"] == 100
    assert fields["cache_read_tokens"] == 40
    assert usage.has_tokens(fields)


def test_token_fields_anthropic_prompt_restore():
    fields = usage.token_fields(
        {
            "input_tokens": 10,
            "output_tokens": 5,
            "cache_read_input_tokens": 30,
            "cache_creation_input_tokens": 20,
        }
    )
    assert fields["prompt_tokens"] == 60
    assert fields["cache_read_tokens"] == 30
    assert fields["cache_write_tokens"] == 20
    assert fields["total_tokens"] is None


def test_token_fields_deepseek_cache():
    fields = usage.token_fields({"prompt_cache_hit_tokens": 12, "total_tokens": 99})
    assert fields["cache_read_tokens"] == 12
    assert fields["total_tokens"] == 99


def test_token_fields_non_dict_is_empty():
    fields = usage.token_fields(None)
    assert not usage.has_tokens(fields)
    assert fields["total_tokens"] is None


def test_credit_units_floor_and_rate():
    assert usage.credit_units(0) == 1
    assert usage.credit_units(None) == 1
    assert usage.credit_units(1500) == 2
    assert usage.credit_units(1000, 2.4) == 3
    assert usage.credit_units(2000, 2.4) == 5
    assert usage.credit_units(2000, -1) == 2
    assert usage.credit_units(2000, "bad") == 2


def test_estimate_units_same_scale_as_credit_units():
    tokens = usage.estimate_tokens_from_chars(2000, 2000)
    assert tokens == 1000
    assert usage.estimate_units(2000, 2000) == usage.credit_units(1000)


def test_answer_text():
    body = {"choices": [{"message": {"content": "你好"}}]}
    assert usage.answer_text(body) == "你好"
    assert usage.answer_text({}) == ""


def _frame(payload):
    import json

    return b"data: " + json.dumps(payload).encode() + b"\n\n"


def test_tracker_split_and_merged_frames():
    first = _frame({"choices": [{"delta": {"content": "hello"}}]})
    second = _frame({"choices": [{"delta": {"content": "世界"}}]})
    last = _frame({"choices": [], "usage": {"prompt_tokens": 10, "completion_tokens": 5, "total_tokens": 15}})
    blob = first + second + last

    tracker = usage.StreamUsageTracker()
    for index in range(0, len(blob), 7):
        tracker.feed(blob[index : index + 7])
    tracker.close()
    assert tracker.content_chars == len("hello世界")
    assert tracker.captured
    assert tracker.fields["total_tokens"] == 15


def test_tracker_without_usage_falls_back_to_chars():
    tracker = usage.StreamUsageTracker()
    tracker.feed(_frame({"choices": [{"delta": {"content": "abcd"}}]}))
    tracker.feed(_frame({"choices": [{"delta": {"reasoning_content": "ef"}}]}))
    tracker.feed(b"data: [DONE]\n\n")
    tracker.close()
    assert not tracker.captured
    assert tracker.content_chars == 6
    assert tracker.fields["total_tokens"] is None


def test_tracker_close_parses_trailing_frame_without_separator():
    tracker = usage.StreamUsageTracker()
    tracker.feed(_frame({"choices": [{"delta": {"content": "x"}}]}))
    tracker.feed(b'data: {"choices": [], "usage": {"total_tokens": 3}}')
    tracker.close()
    assert tracker.fields["total_tokens"] == 3


def test_anthropic_output_tokens_alias():
    fields = usage.token_fields({"input_tokens": 10, "output_tokens": 7})
    assert fields["completion_tokens"] == 7


def test_partial_token_components_are_estimated_not_zero():
    from app.ai import billing

    units = billing.compute_units(
        "m",
        {"prompt_tokens": 100},
        prompt_chars=0,
        completion_chars=400,
        status="success",
    )
    assert units == usage.credit_units(200)
    assert billing._token_source({"prompt_tokens": 100}, 0, 400) == "partial"
