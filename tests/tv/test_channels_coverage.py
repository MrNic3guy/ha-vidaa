"""Comprehensive branch coverage tests for tv/channels.py."""

from __future__ import annotations

from custom_components.vidaa.tv.channels import (
    channel_infos_to_client_channels,
    format_channel_presets_text,
    merge_tv_channels,
    parse_channel_presets,
    parse_channellist_info_payload,
    parse_channellist_payload,
    record_observed_channel,
)


def test_parse_channel_presets_variants() -> None:
    """Cover mapping, list, string separators, reversed pairs, and invalid inputs."""
    assert parse_channel_presets(None) == {}
    assert parse_channel_presets(123) == {}

    from_map = parse_channel_presets(
        {
            "1": {"number": "1", "name": "ABC"},
            "2": "SBS",
            "bad": "Ignored",
        }
    )
    assert from_map == {
        "1": {"number": "1", "name": "ABC"},
        "2": {"number": "2", "name": "SBS"},
    }

    from_list = parse_channel_presets(
        [
            {"channel_num": "7", "channel_name": "Seven"},
            "Nine = 9",
            "10.1: Ten HD",
            "11",
            "",
            "no_digits_here",
        ]
    )
    assert from_list["7"]["name"] == "Seven"
    assert from_list["9"]["name"] == "Nine"
    assert from_list["10.1"]["name"] == "Ten HD"
    assert from_list["11"]["name"] == ""
    assert "no_digits_here" not in from_list
    assert format_channel_presets_text({"1": "ABC", "2": ""}) == "1: ABC\n2"


def test_record_observed_channel_eviction_and_guards() -> None:
    """Cover invalid numbers, protected presets, duplicate suppression, and LRU eviction."""
    infos: dict[str, dict[str, str]] = {"1": {"number": "1", "name": "Preset"}}
    assert record_observed_channel(infos, "invalid", "X") is False
    assert record_observed_channel(infos, "1", "Other", protected_numbers={"1"}) is False
    assert record_observed_channel(infos, "1", "") is False
    assert record_observed_channel(infos, "1", "Preset") is False

    # Evicts oldest non-protected entry when max_entries reached
    assert record_observed_channel(infos, "2", "Two", protected_numbers={"1"}, max_entries=2) is True
    assert record_observed_channel(infos, "3", "Three", protected_numbers={"1"}, max_entries=2) is True
    assert "1" in infos and "2" not in infos and "3" in infos

    # Cannot evict if all entries are protected
    assert record_observed_channel(infos, "4", "Four", protected_numbers={"1", "3"}, max_entries=2) is False


def test_channellist_parsers_and_merge() -> None:
    """Cover channellist info/payload parsing and merge_tv_channels."""
    assert parse_channellist_info_payload("bad") == []
    assert parse_channellist_info_payload({"list": "bad"}) == []
    assert parse_channellist_info_payload(
        [123, {"list_para": "", "list_name": "Empty"}, {"list_para": "p1", "list_name": "DTV"}]
    ) == [{"list_para": "p1", "list_name": "DTV"}]

    assert parse_channellist_payload("bad") == []
    assert parse_channellist_payload({"list": "bad"}) == []
    parsed = parse_channellist_payload(
        [
            "skip",
            {"channel_num": "", "channel_name": "", "channel_param": ""},
            {"channel_num": "7", "channel_name": "Seven", "channel_param": "p7"},
        ]
    )
    assert parsed == [{"channel_num": "7", "channel_name": "Seven", "num": "7", "name": "Seven", "channel_param": "p7"}]

    clients = channel_infos_to_client_channels(
        {"": "blank", "1": "One", "7": {"number": "7", "name": "Seven Fallback"}}
    )
    assert len(clients) == 2
    merged = merge_tv_channels(
        {"1": {"number": "1", "name": "One"}, "7": {"number": "7", "name": "Seven Preset"}},
        [
            {"channel_num": "7", "channel_name": "", "num": "7", "name": "", "channel_param": "p7"},
            {"channel_num": "9", "channel_name": "Nine", "num": "9", "name": "Nine"},
        ],
    )
    assert [m["channel_num"] for m in merged] == ["7", "9", "1"]
    assert merged[0]["channel_name"] == "Seven Preset"
